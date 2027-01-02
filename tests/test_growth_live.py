"""Exercise the published v63000 growth routes with real inventory and no feature overrides."""

import json

from tests import inventory_fixtures, player_fixtures
from client.network_response import NETWORK_RESPONSE_ID
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

from database import core
from database.activities import Activities
from database.character import CharacterInventoryTransaction
import database.core
import game.player
from game import character_definitions, character_evolution, character_inventory, tutorial_catalog, wallet
from tests import fixtures, test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase


class GrowthLiveTests(SignedRequestCase):

    def setUp(self):
        super().setUp()
        player_fixtures.mark_tutorial_complete(self.db, "1")
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", money=10000)

    def grant(self, char, serial, **changes):
        unit = character_definitions.stock_character(self.catalog, char, serial, db=self.db)
        unit.update(changes)
        self.assertTrue(inventory_fixtures.grant(self.db, "1", unit))

    def money(self):
        return wallet.balance(self.db, "1")["money"]

    def synth(self, action, target, *materials, **kwargs):
        def unit(char, serial):
            return dict(char_id=char, serial_no=serial)

        body = dict(unit(*target), material=[unit(*pair) for pair in materials])
        return self.post("request_" + action, synth_json=json.dumps(body), **kwargs)

    def test_favorite_material_shows_protection_without_charging_or_consuming(self):
        self.grant(41, 1, favorites=1)
        before = self.post("request_mypage_chara")["stockCharaList"]
        money = self.money()
        for action in ("synth", "awake_synth", "grace_synth"):
            with self.subTest(action=action):
                self.synth(action, (41, 0), (41, 1), expected=NETWORK_RESPONSE_ID.RETCODE_FAVORITE_ERROR)
                self.assertEqual(self.money(), money)
                self.assertEqual(self.post("request_mypage_chara")["stockCharaList"], before)

    def test_character_page_to_level_and_awakening_persists(self):
        self.grant(73, 0)
        self.grant(41, 1)
        before = self.money()
        page = self.post("request_mypage_chara")
        self.assertEqual(len(page["stockCharaList"]), 3)
        self.assertIn("awakeRaccoonDog", page)
        self.assertIn("synCamData", page)
        increased = self.synth("synth", (41, 0), (73, 0))
        self.assertGreater(increased["new_param"]["exp"], 0)
        self.assertEqual(increased["new_ryo"], self.money())
        self.assertLess(self.money(), before)
        awakened = self.synth("awake_synth", (41, 0), (41, 1))
        self.assertEqual(awakened["new_param"]["awake_param"]["lv"], 3)
        self.assertEqual(awakened["new_ryo"], self.money())
        self.assertEqual(self.post("request_mypage_chara")["stockCharaList"], [awakened["new_param"]])

    def evolution_pair(self):
        for key, model, name, stars in ((73, 1, "慶次郎", 3), (89, 2, "修行中の慶次郎", 4)):
            row = self.catalog[key]
            row.update(name=name, model_id=model, star_id=stars, star_level=stars)
            row["param"].update(em_name=name, model_id=model, rarity_id=stars)
        fixtures.publish_rarities(self.db, self.catalog)

    def test_seed_supports_starter_chains_and_normal_campaign_materials(self):
        catalog = character_definitions.load(self.db)
        routes = character_evolution.routes(self.db, catalog)
        for attribute, key in enumerate((1, 5, 9, 13, 17)):
            self.assertEqual([routes.get(i) for i in range(key, key + 3)], list(range(key + 1, key + 4)))
            for stage in range(4):
                unit = catalog[key + stage]
                param = unit["param"]
                self.assertEqual((unit["star_level"], param["em_attribute"], param["em_maxlv"], param["cost"]),
                                 (stage + 3, attribute, (stage + 1) * 20, (stage + 1) * 3))
                self.assertLess(param["em_hpmini"], param["em_hpmax"])
                self.assertEqual(param["em_spat"]["em_spatname"], "十文字")
                self.assertEqual(param["em_cnat"]["em_cnatname"], f"{'火水風光闇'[attribute]}の刀LV{stage+1}")
            self.assertEqual(catalog[key+3]["param"]["em_cnat4"]["em_cnatname"],
                             f"属性特攻・{'嵐炎氷魔聖'[attribute]}LV4")
        self.assertEqual((catalog[21]["name"], catalog[21]["param"]["em_maxlv"]), ("熱血足軽", 10))
        for key in (21, 22, 37, 45, 49, 61, 65, 67, 69, 71, 83, 87, 91):
            self.assertFalse(catalog[key]["name"].startswith("Character "))
            self.assertLessEqual(catalog[key]["param"]["cost"], 7)
        self.assertEqual(catalog[67]["param"]["em_spat"]["em_spatname"], "裏桜華")
        self.assertEqual(catalog[67]["param"]["em_cnat2"]["em_cnatname"], "戦術の達人LV1")

    def test_starter_not_consumed_as_material_after_leaving_party(self):
        self.grant(73, 0)
        self.post("request_equip", equip_tbl_id=0, tbl_id0_id0=73, tbl_id0_sn0=0)
        before = self.money(), self.post("request_stock")
        self.synth("synth", (73, 0), (41, 0), expected=400)
        self.assertEqual((self.money(), self.post("request_stock")), before)

    def test_synthesis_enforces_five_slots_and_rejects_repeated_consumption(self):
        materials = [(73, sn) for sn in range(6)]
        for identity in materials:
            self.grant(*identity)
        before = self.money()
        self.synth("synth", (41, 0), *materials, http=400)
        self.assertEqual(self.money(), before)
        result = self.synth("synth", (41, 0), *materials[:5])
        self.synth("synth", (41, 0), *materials[:5], expected=400)
        self.assertEqual(result["new_ryo"], self.money())
        self.assertEqual(len(self.post("request_stock")["stock_array"]), 2)

    def test_storage_room_copy_cannot_be_a_base_or_material(self):
        self.evolution_pair()
        self.grant(73, 0)
        self.post("request_send_chara_storage_room", chara_list=json.dumps([
            dict(chara_id=73, serial_no=0, uid=self.catalog[73]["model_id"])]))
        self.assertEqual(self.post("request_evo_chara")["em_id_array"], [])
        self.post("request_evo_chara_id", em_id=73, awake_lv=0, expected=400)
        self.synth("synth", (41, 0), (73, 0), expected=400)

    def add_ingredients(self, names, user="1"):
        from collections import Counter
        from game.evolution_materials import BY_NAME
        for name, count in Counter(names).items():
            key, icon, category, price, bonus, text = BY_NAME[name]
            fixtures.insert_evolution_item(self.db, user, key, count, 123,
                                           (category, icon, price, bonus, name, text))

    def compose(self, user, source, preview, **kwargs):
        required = [dict(item_type=m["item_type"], item_id=m["item_id"], item_sn=m["sn"])
                    for m in preview["material_array"]]
        return self.post("request_evo_compo", user, src_id=source, src_sn=0,
                         dst_id=preview["evo_chara_id"], material_array=json.dumps(required), **kwargs)

    def test_evolution_reads_material_slots_and_routes_from_this_database(self):
        self.evolution_pair()
        self.grant(73, 0, lv=self.catalog[73]["param"]["em_maxlv"])
        with database.core.connect(self.db) as db, db:
            db.execute("UPDATE evolution_recipes SET material_id=1001, name='炎丸薬' "
                       "WHERE book_no=1 AND model_id=1 AND slot_no=2")
        preview = self.post("request_evo_chara_id", em_id=73, awake_lv=0)
        self.assertEqual([m["item_id"] for m in preview["material_array"]], [1001, 1001])
        with database.core.connect(self.db) as db, db:
            db.execute("DELETE FROM evolution_routes WHERE src_book=1 AND src_model=1")
        self.assertEqual(self.post("request_evo_chara")["em_id_array"], [])

    def test_evolution_and_sale_competing_for_one_instance_settle_once(self):
        self.evolution_pair()
        self.grant(73, 0, lv=self.catalog[73]["param"]["em_maxlv"])
        self.add_ingredients(["炎丸薬", "炎の枝"])
        preview = self.post("request_evo_chara_id", em_id=73, awake_lv=0)
        before = self.money()
        selected = Event()
        selling = Event()
        consume = character_evolution.consume
        exists = CharacterInventoryTransaction.save_exists

        # Start a signed sale after evolution has selected the same instance,
        # before it deducts material or changes the player's balance.
        def consume_after_sale_starts(*args):
            selected.set()
            self.assertTrue(selling.wait(10))
            return consume(*args)

        def check_save(tx, user):
            selling.set()
            return exists(tx, user)

        with patch.object(character_evolution, "consume", consume_after_sale_starts), patch.object(
                CharacterInventoryTransaction, "save_exists", check_save):
            with ThreadPoolExecutor(1) as pool:
                result = pool.submit(self.compose, "1", 73, preview)
                self.assertTrue(selected.wait(10))
                self.post("request_stock_sell", chara_list='[{"chara_id":73,"serial_no":0}]', expected=400)
                self.assertEqual(result.result()["ryo"], before - 100)
        stock = self.post("request_stock")["stock_array"]
        self.assertCountEqual([unit["char_id"] for unit in stock], [41, 89])
        items = self.post("request_evo_item_stock")["item_array"]
        self.assertFalse(any(item["evo_item_num"] for item in items))
        self.assertEqual(self.money(), before - 100)

    def test_evolution_and_powerup_competing_for_one_instance_settle_once(self):
        self.evolution_pair()
        self.grant(73, 0, lv=self.catalog[73]["param"]["em_maxlv"])
        self.add_ingredients(["炎丸薬", "炎の枝"])
        preview = self.post("request_evo_chara_id", em_id=73, awake_lv=0)
        starter, source = sorted(self.post("request_mypage_chara")["stockCharaList"],
                                 key=lambda unit: unit["char_id"])
        before = self.money()
        reserved, feeding = Event(), Event()
        available = character_evolution.available
        exists = CharacterInventoryTransaction.save_exists

        # Pause evolution after reserving this save, before reading its rules.
        # A competing power-up must wait without holding those rules hostage.
        def competing_preview(*args):
            reserved.set()
            self.assertTrue(feeding.wait(10))
            return available(*args)

        def check_save(tx, user):
            feeding.set()
            return exists(tx, user)

        with patch.object(character_evolution, "available", competing_preview), patch.object(
                CharacterInventoryTransaction, "save_exists", check_save):
            with ThreadPoolExecutor(1) as pool:
                result = pool.submit(self.compose, "1", 73, preview)
                self.assertTrue(reserved.wait(10))
                self.synth("synth", (starter["char_id"], starter["serial_no"]),
                           (source["char_id"], source["serial_no"]), expected=400)
                self.assertEqual(result.result()["ryo"], before - 100)
        stock = self.post("request_stock")["stock_array"]
        self.assertCountEqual([unit["char_id"] for unit in stock], [41, 89])
        self.assertIn(starter, stock)
        self.assertEqual(self.money(), before - 100)

    def test_evolution_preview_and_commit_return_actual_balance(self):
        self.evolution_pair()
        self.grant(73, 0, lv=self.catalog[73]["param"]["em_maxlv"])
        self.grant(73, 1)
        before = self.money()
        self.assertEqual(self.post("request_evo_chara"), {"em_id_array": [{"em_id": 73}]})
        preview = self.post("request_evo_chara_id", em_id=73, awake_lv=0)
        self.assertEqual(preview["evo_chara_id"], 89)
        self.assertEqual([(m["item_type"], m["item_id"], m["num"]) for m in preview["material_array"]],
                         [(2, 1001, 0), (2, 1002, 0)])
        self.compose("1", 73, preview, expected=400)
        self.assertEqual(self.money(), before)
        self.add_ingredients(["炎丸薬", "炎の枝"])
        self.compose("1", 73, dict(preview, material_array=preview["material_array"][:1]), expected=400)
        result = self.compose("1", 73, preview)
        self.assertEqual(self.money(), before - 100)
        self.assertEqual(result["ryo"], self.money())
        self.compose("1", 73, preview, expected=400)
        self.assertEqual(self.money(), before - 100)
        stock = self.post("request_stock")["stock_array"]
        self.assertCountEqual([c["char_id"] for c in stock], [41, 73, 89])

    def test_six_holy_and_dark_recipes_consume_the_correct_materials(self):
        self.catalog = character_definitions.load(self.db)
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", money=220000)
        for first, base, symbol in ((13, 1040, "聖"), (17, 1030, "魔")):
            recipes = ((("丸薬", "の枝"), [1, 2]),
                       (("の般若仮面", "の般若仮面", "の家紋"), [3, 3, 4]),
                       (("の魂", "の魂", "の印籠", "の印籠", "の神酒"), [5, 5, 6, 6, 7]))
            for step in (2, 1, 0):
                suffixes, ids = recipes[step]
                key = first + step
                self.grant(key, 0, lv=(step + 1)*20)
                preview = self.post("request_evo_chara_id", em_id=key, awake_lv=0)
                self.assertEqual(preview["evo_chara_id"], key + 1)
                self.assertEqual([m["item_id"] for m in preview["material_array"]], [base + i for i in ids])
                self.add_ingredients([symbol + suffix for suffix in suffixes])
                self.compose("1", key, preview)
                self.assertFalse(any(item["evo_item_num"] for item in self.post("request_evo_item_stock")["item_array"]))

    def test_starter_level_to_evolution_retains_selection_and_updates_all_teams(self):
        self.catalog = character_definitions.load(self.db)
        self.tutorial_definitions = tutorial_catalog.load(self.db, self.catalog)
        rates = self.post("request_lvup_param")["rarity"]
        fees = {r["rarity_id"]: r["em_needmoneyev"] for r in rates}
        self.assertEqual([fees[i] for i in (3, 4, 5, 6)], [100, 30000, 80000, 300000])
        for selection, (char, symbol) in enumerate(((1, "炎"), (5, "氷"), (9, "嵐"))):
            user = str(50 + selection)
            self.post("request_savedata_create", user, character_id=selection, inviteCode="")
            player_fixtures.mark_tutorial_complete(self.db, user)
            self.post("request_equip", user, equip_tbl_id=1, tbl_id1_id0=char, tbl_id1_sn0=0)
            material = character_definitions.stock_character(self.catalog, 4, db=self.db)
            material.update(lv=40, exp=20000)
            inventory_fixtures.grant(self.db, user, material)
            result = self.synth("synth", (char, 0), (4, 0), user=user)
            self.assertEqual(result["new_param"]["lv"], 20)
            self.add_ingredients([symbol + "丸薬", symbol + "の枝"], user)
            preview = self.post("request_evo_chara_id", user, em_id=char, awake_lv=99)
            self.assertEqual([m["num"] for m in preview["material_array"]], [1, 1])
            self.assertTrue(preview["first_flag"])
            self.compose(user, char, preview)
            self.assertEqual(game.player.starter_selection(self.db, user), selection)
            self.assertEqual(game.player.supported_character(self.db, user), char)
            stock, = self.post("request_mypage_chara", user)["stockCharaList"]
            self.assertEqual((stock["char_id"], stock["lv"], stock["awake_param"]["lv"]), (char + 1, 1, 0))
            setting = self.post("request_user_stock_chara_setting_get", user, em_id=char+1, serial_no=0)
            self.assertTrue(setting["is_own"])
            teams = self.post("request_equip_data", user)["equipData"]
            self.assertEqual(teams["equip_tbl_id"], 1)
            self.assertEqual([team["charaList"][0]["char_id"] for team in teams["tbl_list"][:2]],
                             [char + 1, char + 1])
            records = self.post("request_dukan", user)["chara_array"]
            history = {r["collection_no"]: (r["got_flag"], r["find_flag"]) for r in records}
            self.assertEqual(history[char], (False, True))
            self.assertEqual(history[char + 1], (True, True))

    def test_fox_orb_reaches_battle_after_awakening_training_and_evolution(self):
        from game import grace
        user = "8"
        self.catalog = character_definitions.load(self.db)
        character_inventory.acquire_starter(self.db, user, 1, 5, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, user)
        orb = grace.ability(1, 1)
        for char, sn, fields in [(4, 0, dict(lv=40, exp=20000)), (5, 1, {}), (788, 0, {}),
                                 (4039, 0, dict(grace_num=1, grace=[orb]))]:
            unit = character_definitions.stock_character(self.catalog, char, sn, db=self.db)
            unit.update(fields)
            self.assertTrue(inventory_fixtures.grant(self.db, user, unit))
        self.add_ingredients(["氷丸薬", "氷の枝"], user)
        before = wallet.balance(self.db, user)["money"]
        self.synth("grace_synth", (5, 0), (788, 0), (5, 1), user=user)
        self.post("request_awake_event_reward", user)
        self.post("request_grace_hoju_synthesis", user, chara_id=5, chara_serial_no=0,
                  fox_chara_id1=4039, fox_chara_serial_no1=0, fox_chara_id2=-1,
                  fox_chara_serial_no2=-1, grace_id_array="[4101]")
        trained = self.synth("synth", (5, 0), (4, 0), user=user)["new_param"]
        self.assertEqual((trained["lv"], trained["awake_param"]["lv"], trained["grace"]), (20, 2, [orb]))
        self.post("request_evo_chara", user)
        preview = self.post("request_evo_chara_id", user, em_id=5, awake_lv=2)
        self.compose(user, 5, preview)
        self.assertEqual(wallet.balance(self.db, user)["money"], before - 400)
        self.assertFalse(any(m["evo_item_num"] for m in self.post("request_evo_item_stock", user)["item_array"]))
        evolved, = self.post("request_mypage_chara", user)["stockCharaList"]
        self.assertEqual((evolved["char_id"], evolved["lv"], evolved["awake_param"]["lv"]), (6, 1, 0))
        leader = self.post("request_battle_compo", user, help=-1, discovery=0, big_boss=False)["equip_array"][0]
        self.assertEqual((leader["char_id"], leader["grace_num"], leader["grace"]), (6, 1, [orb]))
        self.assertEqual(leader["skill"][-1]["em_cnat_red"], 0.01)

    def test_ice_starter_three_evolutions_keep_one_orb_and_all_discoveries(self):
        from game import grace
        self.catalog = character_definitions.load(self.db)
        user = "8"
        character_inventory.acquire_starter(self.db, user, 1, 5, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, user)
        orb = grace.ability(1, 1)
        with core.transaction(self.db, CharacterInventoryTransaction) as tx:
            leader = character_inventory.stock_instance(tx, user, 5, 0)
            leader.update(lv=20, exp=1900, grace_num=1, grace=[orb])
            tx.update_character(user, 5, 0, leader)
        self.add_ingredients(["氷丸薬", "氷の枝", "氷の般若仮面", "氷の般若仮面", "氷の家紋",
                              "氷の魂", "氷の魂", "氷の印籠", "氷の印籠", "氷の神酒"], user)
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, user, money=110000)
        # PazuB 6.3.0 sends one entry per item, including repeated ingredients.
        for src, ids in [(5, [1021, 1022]), (6, [1023, 1023, 1024]), (7, [1025, 1025, 1026, 1026, 1027])]:
            if src > 5:
                material = character_definitions.stock_character(self.catalog, 4, src - 6, db=self.db)
                material.update(lv=40, exp=200000)
                self.assertTrue(inventory_fixtures.grant(self.db, user, material))
                self.synth("synth", (src, 0), (4, src - 6), user=user)
            self.post("request_evo_chara", user)
            preview = self.post("request_evo_chara_id", user, em_id=src, awake_lv=0)
            self.assertEqual([m["item_id"] for m in preview["material_array"]], ids)
            balance = wallet.balance(self.db, user)["money"]
            self.compose(user, src, preview)
            fee = {5: 100, 6: 30000, 7: 80000}[src]
            self.assertEqual(wallet.balance(self.db, user)["money"], balance - fee)
            unit, = self.post("request_mypage_chara", user)["stockCharaList"]
            self.assertEqual((unit["char_id"], unit["lv"], unit["grace_num"], unit["grace"]), (src + 1, 1, 1, [orb]))
        self.assertFalse(any(m["evo_item_num"] for m in self.post("request_evo_item_stock", user)["item_array"]))
        leader = self.post("request_battle_compo", user, help=-1, discovery=0, big_boss=False)["equip_array"][0]
        self.assertEqual((leader["char_id"], leader["grace"]), (8, [orb]))
        book = {c["collection_no"]: (c["got_flag"], c["find_flag"])
                for c in self.post("request_dukan", user)["chara_array"]}
        self.assertEqual([book[k] for k in (5, 6, 7, 8)], [(False, True)] * 3 + [(True, True)])

    def test_evolution_inherits_grace_slots_and_abilities_without_consuming_twice(self):
        from game import grace
        self.catalog = character_definitions.load(self.db)
        orb = grace.ability(1, 8)
        user = "8"
        character_inventory.acquire_starter(self.db, user, 0, 1, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, user)
        unit = character_definitions.stock_character(self.catalog, 2, 0, db=self.db)
        unit.update(lv=40, grace_num=2, grace=[orb], favorites=1)
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, user, money=30000)
        inventory_fixtures.grant(self.db, user, unit)
        self.add_ingredients(["炎の般若仮面", "炎の般若仮面", "炎の家紋"], user)
        preview = self.post("request_evo_chara_id", user, em_id=2, awake_lv=0)
        self.assertEqual(preview["chara_param"]["grace_slot_get_list_id"], -1)
        self.compose(user, 2, preview)
        self.compose(user, 2, preview, expected=400)
        evolved, = [u for u in self.post("request_stock", user)["stock_array"] if u["char_id"] == 3]
        self.assertEqual((evolved["favorites"], evolved["grace_num"]), (1, 2))
        self.assertEqual(evolved["grace"][0], orb)
        self.assertEqual(evolved["grace"][1]["em_grace_id"], -1)
        self.assertEqual(evolved["skill"][-1]["em_cnat_red"], 0.08)

    def test_repeated_materials_and_fee_are_atomic(self):
        self.catalog = character_definitions.load(self.db)
        self.grant(2, 0, lv=40)
        preview = self.post("request_evo_chara_id", em_id=2, awake_lv=0)
        self.assertEqual([m["item_id"] for m in preview["material_array"]], [1003, 1003, 1004])
        self.add_ingredients(["炎の般若仮面", "炎の般若仮面", "炎の家紋"])
        fixtures.update_wallet(self.db, "1", 29999, 0)
        inventory = self.post("request_evo_item_stock")
        self.compose("1", 2, preview, expected=400)
        self.assertEqual(self.post("request_evo_item_stock"), inventory)
        self.assertEqual(self.money(), 29999)
        fixtures.update_wallet(self.db, "1", 30000, 0)
        self.assertEqual(self.compose("1", 2, preview)["ryo"], 0)
        self.assertFalse(any(x["evo_item_num"] for x in self.post("request_evo_item_stock")["item_array"]))

    def test_grace_growth_requires_configured_slots_and_eligible_material(self):
        with database.core.connect(self.db) as db, db:
            db.execute("DELETE FROM character_grace_capabilities WHERE char_id=41")
        self.grant(41, 1, isGraceSynthesis=True)
        self.synth("grace_synth", (41, 0), (41, 1), expected=400)
        with database.core.connect(self.db) as db, db:
            db.execute("INSERT INTO character_grace_capabilities(char_id, max_slots) VALUES(41, 1)")
        result = self.synth("grace_synth", (41, 0), (41, 1))
        self.assertEqual(result["new_param"]["grace_num"], 1)
        self.assertEqual(self.post("request_stock")["stock_array"], [result["new_param"]])

    def test_evolution_material_sale_credits_inventory_price_and_refuses_overdraw(self):
        fixtures.insert_evolution_item(self.db, "1", 77, 3, 123, (4, 8, 5, 2, "素材", "説明"))
        before = self.post("request_update_money")
        args = dict(evo_item_id=77, evo_item_num=2)
        receipt = self.post("request_sell_evo_item", **args)
        self.assertEqual(receipt, dict(sell_money=10, new_money=before["money"] + 10,
                                       sell_anitama=4, new_anitama=before["anitama"] + 4))
        self.post("request_sell_evo_item", **args, http=409)
        self.assertEqual(self.post("request_evo_item_stock")["item_array"][0]["evo_item_num"], 1)
        self.assertEqual(self.post("request_update_money"),
                         dict(money=receipt["new_money"], anitama=receipt["new_anitama"]))


class TrainingBalanceTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp
    grant = GrowthLiveTests.grant
    money = GrowthLiveTests.money
    synth = GrowthLiveTests.synth

    @patch("game.character_synthesis.randbelow", return_value=99)
    def test_seven_star_training_and_duplicate_match_inventory_preview(self, roll):
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", money=10000)
        for serial in range(3):
            self.grant(2968, serial)
        preview = self.post("request_mypage_chara")
        unit = next(u for u in preview["stockCharaList"] if u["char_id"] == 2968)
        self.assertEqual((unit["param"]["cost"], unit["param"]["em_grace_max"],
                          unit["isGraceSynthesis"], unit["awake_param"]["cost"]), (23, 2, True, 200))
        rates = {r["rarity_id"]: r for r in self.post("request_lvup_param")["rarity"]}
        self.assertEqual((rates[7]["em_base_exp"], rates[7]["em_needmoneypu"]), (2000, 200))
        money = self.money()
        upgraded = self.synth("synth", (2968, 0), (2968, 1))
        self.assertEqual((upgraded["new_param"]["exp"], upgraded["new_ryo"]), (3000, money - 200))
        opened = self.synth("grace_synth", (2968, 0), (2968, 2))
        self.assertEqual(opened["new_ryo"], money - 400)
        saved, = [u for u in self.post("request_stock")["stock_array"] if u["char_id"] == 2968]
        self.assertEqual((saved["awake_param"]["lv"], saved["grace_num"]), (1, 1))

    @patch("game.character_synthesis.randbelow", lambda _: 99)
    def test_colored_cats_share_rarity_rates_without_changing_normal_materials(self):
        for key in (1381, 1385, 3091):
            self.grant(key, 0)
        owned = {u["char_id"]: u["param"] for u in self.post("request_stock")["stock_array"]}
        rates = {r["rarity_id"]: r for r in self.post("request_lvup_param")["rarity"]}
        for key, rarity, exp in ((1381, 105, 9000), (1385, 103, 1000), (3091, 106, 27000)):
            self.assertEqual(owned[key]["rarity_id"], rarity)
            self.assertEqual(rates[rarity]["em_base_exp"], exp)
        self.assertEqual(rates[3]["em_base_exp"], 400)
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", money=1000)
        updated = self.synth("synth", (1, 0), (1385, 0))
        self.assertEqual(updated["new_param"]["exp"], 1500)

    def test_preview_and_charge_follow_current_awakening_price(self):
        self.grant(1, 1)
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", money=1000)
        with core.connect(self.db) as db, db:
            db.execute("UPDATE character_parameters SET awake_cost=125 WHERE id=1")
        self.catalog = character_definitions.load(self.db)
        preview = self.post("request_mypage_chara")["stockCharaList"]
        self.assertEqual({u["awake_param"]["cost"] for u in preview}, {125})
        before = self.money()
        result = self.synth("grace_synth", (1, 0), (1, 1))
        self.assertEqual((result["new_ryo"], result["new_param"]["awake_param"]["cost"]), (before - 125, 125))

    @patch("game.character_synthesis.randbelow", lambda _: 99)
    def test_level_ten_preview_matches_deduction_without_changing_sale_rate(self):
        self.grant(2968, 0, lv=10, exp=3402)
        self.grant(7993, 0)
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", money=1000)
        page = self.post("request_mypage_chara")
        self.assertEqual((page["ryo_cost_rate"], page["ryo_lv_rate"]), (0.25, 1.0))
        before = self.money()
        result = self.synth("synth", (2968, 0), (7993, 0))
        self.assertEqual(result["new_ryo"], before - 650)
