from game.player import usable_item_count
import json
import unittest
from unittest import mock

from game import play_actions
from client.network_response import NETWORK_RESPONSE_ID
from resources.resource_catalog import ROOT_PATH, ResourceCatalog

from database import core
from database.activities import Activities
from game import character_definitions, character_inventory, evolution_inventory
from game import gifts, wallet
from tools import rds
from tools.character_data import character_reference
from . import test_campaign_protocol, test_simulated_routes


class ExchangeTrainingTests(test_simulated_routes.SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    def test_recorded_kings_preview_debit_and_stock_match(self):
        kings = [(8773, "古の七王・ミチナガ", 4, "character_53"),
                 (8526, "古の七王・ツクヨミ", 3, "character_51"),
                 (7630, "古の七王・アマテラス", 0, "character_46"),
                 (7628, "古の七王・キヨモリ", 1, "character_37"),
                 (7632, "古の七王・オシクマ", 3, "character_39"),
                 (7634, "古の七王・ナガヤオウ", 4, "character_43")]
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=480000 - tx.wallet_balance("1")[1])
        menu = self.post("request_exchange_anitama", exchange_type=0)
        rows = menu["m_exchange_list"][:6]
        self.assertEqual([(r["em_item_id"], r["name"], r["attribute"], r["em_picture_name"])
                          for r in rows], kings)
        with mock.patch.object(character_inventory.GrantBatch, "grant", side_effect=LookupError):
            with self.assertRaises(LookupError):
                play_actions.handle(self.db, "1", "exchange_anitama_execute",
                                    {"em_id": rows[0]["em_id"]}, self.catalog)
        self.assertEqual(self.post("request_exchange_anitama", exchange_type=0), menu)
        for i, (row, (key, name, attr, _)) in enumerate(zip(rows, kings)):
            self.assertEqual((row["em_price"], row["em_item_num"], row["rare"]), (80000, 1, 6))
            info = self.post("request_exchange_anitama_chara_status", em_id=row["em_id"])
            self.assertEqual((info["char_id"], info["param"]["em_name"], info["param"]["model_id"]),
                             (key, name, key - 1))
            receipt = self.post("request_exchange_anitama_execute", em_id=row["em_id"])
            self.assertEqual((receipt["anitama"], receipt["new_anitama"]), (80000, (5 - i) * 80000))
        self.post("request_exchange_anitama_execute", em_id=rows[0]["em_id"],
                  expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_NOANITAMA)
        stock = self.post("request_stock")["stock_array"]
        self.assertCountEqual([(u["char_id"], u["param"]["model_id"], u["param"]["em_attribute"],
                                u["param"]["rarity_id"]) for u in stock if u["char_id"] != 1],
                              [(key, key - 1, attr, 6) for key, _, attr, _ in kings])
        updated = self.post("request_exchange_anitama", exchange_type=0)
        self.assertEqual([r["item_exchange_num"] for r in updated["m_exchange_list"][:6]], [1] * 6)

    def test_unpriced_four_star_offers_reject_old_ids_without_affecting_stock(self):
        removed = {8155: "満天姫", 8412: "平岡円四郎", 8527: "一条美賀子"}
        with core.connect(self.db) as db, db:
            db.execute("UPDATE character_models SET model_id=CASE id WHEN 8527 THEN 8642 ELSE 8527 END "
                       "WHERE id IN (8527,8642)")
            db.executemany("UPDATE characters SET name=%s,star_id=4 WHERE id=%s",
                           [(name, key) for key, name in removed.items()])
        self.catalog = character_definitions.load(self.db)
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=80000)
            batch = character_inventory.GrantBatch(tx, "1", self.catalog)
            for key in removed:
                batch.grant(key)
        stock = self.post("request_stock")["stock_array"]
        self.assertTrue(removed.keys() <= {r["char_id"] for r in stock})
        menu = self.post("request_exchange_anitama", exchange_type=0)
        self.assertTrue(removed.keys().isdisjoint(r["em_id"] for r in menu["m_exchange_list"]))
        for key in removed:
            for action in ("chara_status", "execute"):
                self.post("request_exchange_anitama_" + action, em_id=key,
                          expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_INVALID)
        self.assertEqual(self.post("request_exchange_anitama", exchange_type=0), menu)
        self.assertEqual(self.post("request_stock")["stock_array"], stock)

    def test_kings_use_current_character_ids_not_banner_or_model_numbers(self):
        bindings = [(8643, 8773), (8641, 8526), (7488, 7630),
                    (7486, 7628), (7490, 7632), (7492, 7634)]
        with core.connect(self.db) as db, db:
            for key, model in bindings:
                name, stars, attr = character_reference.base_fields(model)
                db.execute("UPDATE character_models SET model_id=CASE id WHEN %s THEN %s ELSE %s END "
                           "WHERE id IN (%s,%s)", (key, model, key, key, model))
                db.execute("UPDATE characters SET name=%s,star_id=%s WHERE id=%s", (name, stars, key))
                db.execute("UPDATE character_parameters SET em_attribute=%s WHERE id=%s", (attr, key))
        self.catalog = character_definitions.load(self.db)
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=480000)
        rows = self.post("request_exchange_anitama", exchange_type=0)["m_exchange_list"][:6]
        self.assertEqual([(r["em_item_id"], r["icon_id"]) for r in rows], bindings)
        for row, (key, model) in zip(rows, bindings):
            info = self.post("request_exchange_anitama_chara_status", em_id=row["em_id"])
            self.assertEqual((info["char_id"], info["param"]["model_id"]), (key, model - 1))
            result = self.post("request_exchange_anitama_execute", em_id=row["em_id"])
            self.assertEqual(result["anitama"], 80000)
        stock = self.post("request_stock")["stock_array"]
        self.assertCountEqual([(u["char_id"], u["param"]["model_id"] + 1)
                               for u in stock if u["char_id"] != 1], bindings)

    def test_crest_and_soul_price_tags_require_matching_icons(self):
        with core.connect(self.db) as db, db:
            db.executemany("INSERT INTO gift_materials(id,category,icon,price,anitama,name,description) "
                           "VALUES (%s,9,%s,25,2,%s,'test')",
                           [(821, 186, "日輪の嵐魂"), (822, 188, "日輪の魔魂"), (823, 187, "日輪の聖魂"),
                            (824, 102, "武田氏家紋"), (825, 137, "島津氏家紋"), (826, 138, "島津氏家紋＋"),
                            (827, 137, "島津氏家紋＋"), (828, 105, "武田氏家紋＋"), (829, 187, "日輪の魔魂")])
        rows = self.post("request_exchange_anitama", exchange_type=1)["m_exchange_list"]
        self.assertCountEqual([(r["em_item_id"], r["em_price"]) for r in rows if 821 <= r["em_item_id"] <= 829],
                              [(821, 10000), (822, 10000), (823, 10000), (824, 10000), (825, 10000), (826, 20000)])

    def test_recorded_shelf_and_sale_in_fresh_database(self):
        rows = self.post("request_exchange_anitama", exchange_type=1)["m_exchange_list"]
        special = {r["icon_id"]: r for r in rows if r["icon_id"] > 44}
        self.assertEqual(len(rows), 84)
        self.assertEqual(len(special), 44)
        self.assertEqual([r["name"] for r in rows[-8:-5]], ["虹の龍玉", "白の龍玉", "黒の龍玉"])
        self.assertEqual({r["attribute"] for r in rows}, {-1})
        self.assertEqual([(r["em_item_id"], r["name"], r["em_price"]) for r in rows[-5:]],
                         [(2066, "炎の龍玉", 2500), (2067, "青の龍玉", 2500), (2068, "嵐の龍玉", 2500),
                          (2069, "聖の龍玉", 2500), (2070, "魔の龍玉", 2500)])
        self.assertEqual([special[i]["em_price"] for i in (190, 129, 130, 73, 71, 72)],
                         [3000, 10000, 20000, 4000, 3000, 3000])
        self.assertEqual(special[129]["name"], "朝倉氏家紋")
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=30000)
        for icon in (187, 188, 73):
            self.post("request_exchange_anitama_execute", em_id=special[icon]["em_id"])
        stock = evolution_inventory.stock(self.db, "1")
        self.assertCountEqual([(m["icon_id"], m["ctgry_id"], m["price"], m["anitama"]) for m in stock],
                              [(187, 5, 1, 0), (188, 4, 1, 0), (73, 6, 1, 0)])
        result = evolution_inventory.sell(self.db, "1", special[73]["em_item_id"], 1)
        self.assertEqual((result["sell_money"], result["sell_anitama"]), (1, 0))

    def test_dragon_orbs_purchased_from_materials_feed_seven_star_evolution(self):
        with core.connect(self.db) as db, db:
            for model in (7687, 7688):
                name, stars, _ = character_reference.base_fields(model)
                db.execute("UPDATE characters SET name=%s,star_id=%s WHERE id=%s", (name, stars, model))
        self.catalog = character_definitions.load(self.db)
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=15000, money=300000)
            base = character_inventory.GrantBatch(tx, "1", self.catalog).grant(7687, level=80)
        menu = self.post("request_exchange_anitama", exchange_type=1)
        offers = {r["name"]: r["em_id"] for r in menu["m_exchange_list"]}
        balance = menu["m_user_anitama"]
        for name, price in (("虹の龍玉", 4000), ("白の龍玉", 3000), ("黒の龍玉", 3000)):
            receipt = self.post("request_exchange_anitama_execute", em_id=offers[name])
            balance -= price
            self.assertEqual((receipt["anitama"], receipt["new_anitama"]), (price, balance))
        self.assertEqual(self.post("request_exchange_anitama", exchange_type=1)["m_user_anitama"], balance)
        preview = self.post("request_evo_chara_id", em_id=7687, awake_lv=0)
        self.assertEqual([(m["item_id"], m["num"]) for m in preview["material_array"]],
                         [(2067, 0), (2067, 0), (2071, 1), (2072, 1), (2073, 1)])
        request = dict(src_id=7687, src_sn=base["serial_no"], dst_id=7688,
                       material_array=json.dumps([dict(item_type=2, item_id=m["item_id"], item_sn=-1)
                                                  for m in preview["material_array"]]))
        self.post("request_evo_compo", **request, expected=400)
        for count in (1, 2):
            receipt = self.post("request_exchange_anitama_execute", em_id=offers["青の龍玉"])
            self.assertEqual(receipt["new_anitama"], balance - 2500 * count)
            preview = self.post("request_evo_chara_id", em_id=7687, awake_lv=0)
            self.assertEqual([m["num"] for m in preview["material_array"]], [count, count, 1, 1, 1])
            if count == 1:
                self.post("request_evo_compo", **request, expected=400)
        self.post("request_evo_compo", **request)
        self.assertFalse(any(r["evo_item_num"] for r in self.post("request_evo_item_stock")["item_array"]))

    def test_existing_catalog_adds_missing_orbs_once_without_overwriting_edits(self):
        with core.connect(self.db) as db, db:
            db.execute("DELETE FROM gift_materials WHERE id IN (2066,2068,2069,2070)")
            db.execute("UPDATE gift_materials SET description='edited' WHERE id=2067")
        before = gifts.configuration(self.db, self.catalog)[0]
        self.assertEqual(rds.install_dragon_orbs(self.db), [2066, 2068, 2069, 2070])
        self.assertEqual(rds.install_dragon_orbs(self.db), [])
        version, _, _, materials = gifts.configuration(self.db, self.catalog)
        self.assertEqual(int(version), int(before) + 1)
        self.assertEqual(next(m["description"] for m in materials if m["id"] == 2067), "edited")
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=12500)
        menu = self.post("request_exchange_anitama", exchange_type=1)
        for row in menu["m_exchange_list"][-5:]:
            self.post("request_exchange_anitama_execute", em_id=row["em_id"])
        self.assertEqual(wallet.balance(self.db, "1")["anitama"], menu["m_user_anitama"] - 12500)
        self.assertCountEqual([(r["evo_item_id"], r["icon_id"], r["evo_item_num"])
                               for r in self.post("request_evo_item_stock")["item_array"]],
                              [(2066, 66, 1), (2067, 67, 1), (2068, 68, 1), (2069, 69, 1), (2070, 70, 1)])

    def test_conflicting_orb_id_aborts_the_whole_import(self):
        with core.connect(self.db) as db, db:
            db.execute("DELETE FROM gift_materials WHERE id=2066")
            db.execute("UPDATE gift_materials SET name='別素材' WHERE id=2070")
        before = gifts.configuration(self.db, self.catalog)
        with self.assertRaisesRegex(ValueError, "2070"):
            rds.install_dragon_orbs(self.db)
        self.assertEqual(gifts.configuration(self.db, self.catalog), before)

    def test_training_offers_have_separate_receipts_and_usable_stock(self):
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=800, money=50000)
        menu = self.post("request_exchange_anitama", exchange_type=0)
        rows = [r for r in menu["m_exchange_list"] if r["em_item_id"] in (788, 424)]
        self.assertEqual([(r["em_item_id"], r["em_item_num"], r["em_price"], r["em_picture_name"])
                          for r in rows], [(788, 3, 500, "character_14"), (788, 1, 200, "character_05"),
                                           (424, 1, 100, "character_09")])
        self.assertEqual(len({r["em_id"] for r in rows}), 3)
        self.assertEqual(rows[0]["name"], rows[1]["name"] + "×3")
        balance = menu["m_user_anitama"]
        for row in rows:
            info = self.post("request_exchange_anitama_chara_status", em_id=row["em_id"])
            self.assertEqual(info["char_id"], row["em_item_id"])
            receipt = self.post("request_exchange_anitama_execute", em_id=row["em_id"])
            balance -= row["em_price"]
            self.assertEqual(receipt["new_anitama"], balance)
        stock = self.post("request_mypage_chara")["stockCharaList"]
        def units(key):
            return [dict(char_id=key, serial_no=u["serial_no"]) for u in stock if u["char_id"] == key]
        self.assertEqual((len(units(788)), len(units(424))), (4, 1))
        for action, key in (("awake_synth", 788), ("synth", 424)):
            body = dict(units(1)[0], material=units(key))
            self.post("request_" + action, synth_json=json.dumps(body))
        result, = self.post("request_mypage_chara")["stockCharaList"]
        self.assertEqual(result["awake_param"]["lv"], 4)
        self.assertEqual(result["lv"], 20)

    def test_bundle_needs_three_empty_slots(self):
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=500)
        menu = self.post("request_exchange_anitama", exchange_type=0)
        bundle, = [r for r in menu["m_exchange_list"] if r["em_item_num"] == 3]
        with mock.patch("game.shop_limits.saved_limits", return_value={"storage": 3}):
            self.post("request_exchange_anitama_execute", em_id=bundle["em_id"],
                      expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_FAILED)
        self.assertEqual(self.post("request_exchange_anitama", exchange_type=0), menu)
        self.assertEqual(len(self.post("request_stock")["stock_array"]), 1)

    def test_special_materials_require_registered_inventory_definitions(self):
        with core.connect(self.db) as db, db:
            db.executemany("INSERT INTO gift_materials(id,category,icon,price,anitama,name,description) "
                           "VALUES (%s,9,%s,25,2,%s,'test')",
                           [(801, 73, "虹の龍玉"), (802, 71, "白の龍玉"), (803, 72, "黒の龍玉"),
                            (804, 72, "別素材"), (805, 71, "黒の龍玉"),
                            (806, 184, "日輪の炎魂"), (807, 185, "日輪の氷魂"), (808, 184, "日輪の氷魂")])
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=30000)
        menu = self.post("request_exchange_anitama", exchange_type=1)
        offers = [r for r in menu["m_exchange_list"] if 801 <= r["em_item_id"] <= 808]
        self.assertCountEqual([(r["em_item_id"], r["em_price"]) for r in offers],
                              [(801, 4000), (802, 3000), (803, 3000), (806, 10000), (807, 10000)])
        for row in offers:
            self.post("request_exchange_anitama_execute", em_id=row["em_id"])
        self.assertEqual(wallet.balance(self.db, "1")["anitama"], menu["m_user_anitama"] - 30000)
        self.assertCountEqual([(r["icon_id"], r["ctgry_id"], r["price"], r["anitama"])
                              for r in evolution_inventory.stock(self.db, "1")],
                              [(71, 9, 25, 2), (72, 9, 25, 2), (73, 9, 25, 2),
                               (184, 9, 25, 2), (185, 9, 25, 2)])


class ExchangeAnitamaTests(unittest.TestCase):
    setUp = test_simulated_routes.SimulationTests.setUp
    post = test_simulated_routes.SimulationTests.post

    def offers(self, page, user="1"):
        return self.post("request_exchange_anitama", user, exchange_type=page)["m_exchange_list"]

    def test_artwork_alone_does_not_enable_an_unidentified_character(self):
        unit = self.catalog[73]
        unit["model_id"] = unit["param"]["model_id"] = 7628
        unit["name"] = unit["param"]["em_name"] = "Character 73"
        self.assertEqual(self.offers(0), [])
        self.post("request_exchange_anitama_chara_status", em_id=73, expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_INVALID)
        self.post("request_exchange_anitama_execute", em_id=73, expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_INVALID)

    def test_picture_matches_model_and_missing_bundle_disables_exchange(self):
        unit = self.catalog[73]
        unit["model_id"] = unit["param"]["model_id"] = 7628
        unit["star_level"] = unit["param"]["rarity_id"] = 6
        unit["name"] = unit["param"]["em_name"] = "古の七王・キヨモリ"
        unit["param"]["em_attribute"] = 1
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "exchange.165", 1)
        row, = self.offers(0)
        self.assertEqual((row["em_id"], row["em_item_id"], row["em_picture_name"],
                          row["item_exchange_num"]), (73, 73, "character_37", 0))
        resources = ResourceCatalog()
        resources.configured = True
        def request(action, **payload):
            return play_actions.handle(self.db, "1", action, payload, self.catalog, resources=resources)
        self.assertEqual(request("exchange_anitama")["m_exchange_list"], [])
        with self.assertRaises(LookupError):
            request("exchange_anitama_execute", em_id=73)
        resources.files[f"{ROOT_PATH}/Android/UI/img_kakeracharacter/character_37.assetbundle"] = True
        self.assertEqual(request("exchange_anitama")["m_exchange_list"], [row])
        self.assertTrue(all(not entry["em_picture_name"] for page in (1, 2) for entry in self.offers(page)))

    @mock.patch("game.shop_catalog._characters", return_value=[(41, 41, "test_picture", 80000, 1)])
    def test_fresh_tabs_and_repeated_exchange_are_independent(self, _characters):
        pages = [self.offers(page) for page in range(3)]
        keys = set()
        for page, rows in enumerate(pages):
            self.assertTrue(rows)
            for row in rows:
                self.assertNotIn(row["em_id"], keys)
                keys.add(row["em_id"])
                self.assertEqual(row["em_exchange_type"], page)
                self.assertEqual(row["item_exchange_num"], 0)
                self.assertEqual(row["em_item_limit"], -1)
                self.assertTrue(row["new_flag"])
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=2 * sum(page[0]["em_price"] for page in pages))
        for page, rows in enumerate(pages):
            for count in (1, 2):
                self.post("request_exchange_anitama_execute", em_id=rows[0]["em_id"])
                updated = self.offers(page)
                self.assertEqual(updated[0]["item_exchange_num"], count)
                self.assertEqual(updated[0]["em_item_limit"], -1)
                self.assertFalse(updated[0]["new_flag"])
                self.assertEqual(updated[1:], rows[1:])
            self.assertEqual(self.offers(page, "2"), rows)
        material, = evolution_inventory.stock(self.db, "1")
        self.assertEqual((material["evo_item_id"], material["evo_item_num"]),
                         (pages[1][0]["em_item_id"], 2))
        with core.transaction(self.db, Activities) as tx:
            self.assertEqual(usable_item_count(tx, "1", pages[2][0]["em_item_id"]), 2)

    def test_full_material_stack_rejects_exchange_without_debit_or_purchase(self):
        from database import gift_store
        from game import gifts, shop_limits

        offer = self.offers(1)[0]
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=offer["em_price"])
            materials = gifts.material_map(gift_store.materials(tx.connection))
            reward = dict(kind="material", id=offer["em_item_id"], amount=shop_limits.INITIAL_EVO_ITEM_MAX)
            gifts.grant(tx, "1", reward, None, {}, materials, 123)
        before = wallet.balance(self.db, "1"), evolution_inventory.stock(self.db, "1")
        self.post("request_exchange_anitama_execute", em_id=offer["em_id"],
                  expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_FAILED)
        self.assertEqual((wallet.balance(self.db, "1"), evolution_inventory.stock(self.db, "1")), before)
        self.assertEqual(self.offers(1)[0], offer)

    def test_invalid_page_and_failed_exchange_leave_counters_untouched(self):
        self.post("request_exchange_anitama", exchange_type=3, http=400)
        self.post("request_exchange_anitama", exchange_type=True, http=400)
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=-tx.wallet_balance("1")[1])
        before = self.offers(2)
        self.post("request_exchange_anitama_execute", em_id=before[0]["em_id"],
                  expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_NOANITAMA)
        self.assertEqual(wallet.balance(self.db, "1")["anitama"], 0)
        with core.transaction(self.db, Activities) as tx:
            self.assertEqual(usable_item_count(tx, "1", before[0]["em_item_id"]), 0)
        self.post("request_exchange_anitama_execute", em_id=9999999, expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_INVALID)
        self.assertEqual(self.offers(2), before)
