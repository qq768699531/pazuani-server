import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from tests import definition_fixtures, inventory_fixtures, player_fixtures
from tests.fixtures import trace_sql
from tests.mysql_instance import seed_db, test_db
from email.message import Message
from types import SimpleNamespace
from unittest import mock

from web import account_handler
from game import character_definitions
from game import character_inventory
from game import character_synthesis, numeric_rules
from game.domain import synthesis
from game.domain.numeric_rules import character_cumulative_experience_for_level
from database import core
from database.activities import Activities
from database.character import CharacterInventoryTransaction
import database
from game import wallet
from database import definitions as definition_database
from client import service
from game import definition_edits as admin
from game import inventory_edits as inventory_database
from . import fixtures
from tests.test_simulated_routes import SignedRequestCase


class VideoAwakeningTests(unittest.TestCase):
    def test_machida_last_level_and_overflow_only_count_the_actual_gain(self):
        target = dict(char_id=7688, grace_num=0, param=dict(model_id=7688, rarity_id=7),
                      awake_param=dict(lv=98, cost=2000, hp_up=12754, atk_up=9782, rec_up=678, sp_up=234))
        material = dict(char_id=7688, awake_param=dict(lv=0))
        rules = dict(awakening_max_level=99, awakening_attribute_per_level=5)
        start = dict(target, awake_param=dict(target["awake_param"], lv=74, hp_up=10714,
                                              atk_up=8462, rec_up=582, sp_up=210))
        middle, _ = synthesis.calculate(start, [material] * 5, "awake", rules, {},
                                        capability=0, campaign_active=False)
        values = middle["awake_param"]
        self.assertEqual((values["lv"], 2331 + values["hp_up"], 2410 + values["atk_up"],
                          1027 + values["rec_up"]), (79, 13470, 11147, 1629))
        for copies in (1, 2):
            result, _ = synthesis.calculate(target, [material] * copies, "awake", rules, {},
                                            capability=0, campaign_active=False)
            awake = result["awake_param"]
            self.assertEqual([awake[k] for k in ("lv", "hp_up", "atk_up", "rec_up", "sp_up")],
                             [99, 12839, 9837, 682, 235])


class SynthesisLimitTests(SignedRequestCase):
    def test_new_badge_ack_after_material_consumption(self):
        self.catalog = character_definitions.load(self.db)
        character_inventory.acquire_starter(self.db, "8", 0, 1, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "8")
        fixtures.update_wallet(self.db, "8", 1063470, 120)
        for char in (8220, 426):
            unit = character_definitions.stock_character(self.catalog, char, 0, db=self.db)
            inventory_fixtures.grant(self.db, "8", unit)
        material = dict(chara_id=426, serial_no=0, uid=0)
        target = dict(chara_id=8220, serial_no=0, uid=0)
        body = dict(char_id=8220, serial_no=0, material=[dict(char_id=426, serial_no=0)])
        result = self.post("request_synth", "8", synth_json=json.dumps(body))

        def acknowledge(rows, expected=0):
            self.post("request_update_newflag_user_stock", "8", chara_list=json.dumps(rows),
                      isStorageRoom=False, expected=expected)

        acknowledge([material])
        acknowledge([dict(material, uid=True)], expected=400)
        self.post("request_update_favorites_user_stock", "8", expected=400,
                  chara_list=json.dumps([dict(material, favorites=1)]), isStorageRoom=False)
        acknowledge([target, dict(material, serial_no=1)], expected=400)
        self.assertTrue(next(u for u in self.post("request_stock", "8")["stock_array"]
                             if u["char_id"] == 8220)["new_flag"])
        acknowledge([target, material])
        acknowledge([material, target])
        saved = self.post("request_stock", "8", session_id="resumed")["stock_array"]
        upgraded, = [u for u in saved if u["char_id"] in (8220, 426)]
        self.assertEqual((upgraded["char_id"], upgraded["exp"], upgraded["new_flag"]),
                         (8220, result["new_param"]["exp"], False))
        self.assertEqual(self.post("request_update_money", "8")["money"], result["new_ryo"])


    @mock.patch("game.character_synthesis.randbelow", lambda _: 99)
    def test_same_attribute_chain_only_inherits_half_the_material_experience(self):
        self.catalog = character_definitions.load(self.db)
        character_inventory.acquire_starter(self.db, "8", 0, 1, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "8")

        def feed(target, material):
            body = dict(char_id=target[0], serial_no=target[1],
                        material=[dict(char_id=21, serial_no=material)])
            return self.post("request_synth", "8", synth_json=json.dumps(body))["new_param"]

        previous = None
        experience = []
        for _ in range(7):
            args = dict(cam_mode=False, area_id=2001)
            self.post("request_battleSeq", "8", **args, help_user_id=0)
            self.post("request_useStamina", "8", **args, use_stamina=-1)
            recruit, = self.post("request_battle_clr", "8", btlclr_json='{"area_id":2001}')["chara_array"]
            self.assertEqual(recruit["char_id"], 21)
            if previous is not None:
                unit = feed((21, recruit["serial_no"]), previous)
                experience.append(unit["exp"])
            previous = recruit["serial_no"]

        # 每次先截断一半累计经验，再叠加基础 100 和同属性加成。
        self.assertEqual(experience, [150, 262, 346, 409, 456, 492])
        saved = self.post("request_stock", "8", session_id="resumed")["stock_array"]
        soldier, = [unit for unit in saved if unit["char_id"] == 21]
        self.assertEqual((soldier["lv"], soldier["exp"]), (4, 492))
        self.assertEqual(feed((1, 0), previous)["exp"], 519)


class SynthesisTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = test_db(directory.name)
        fixtures.create_saves(self.path, [("one", 1), ("two", 1)])
        for user in ("one", "two"):
            fixtures.insert_wallet(self.path, user, 100000, 10)
        self.catalog = character_definitions.load(self.path)
        for user in ("one", "two"):
            for serial in range(3):
                character = character_definitions.stock_character(self.catalog, 1, serial, db=seed_db())
                inventory_fixtures.grant(self.path, user, character)

    def change(self, serial, **changes):
        records = inventory_database.instances(self.path, "one")["instances"]
        row = next(row for row in records if row["serial_no"] == serial)
        return inventory_database.update_instances(self.path, "one", [{
            "char_id": 1, "serial_no": serial, "expected": row["revision"], "changes": changes,
        }])

    def set_materials(self, materials):
        rules = definition_database.read_rules(self.path, "character_synthesis_rules")
        rules["awakening_materials"] = materials
        definition_fixtures.save_rules(self.path, "character_synthesis_rules", rules)

    def set_target_star_id(self, star_id):
        with core.transaction(self.path, CharacterInventoryTransaction) as transaction:
            for user in ("one", "two"):
                for serial in range(3):
                    data = character_inventory.stock_instance(transaction, user, 1, serial)
                    data["param"]["rarity_id"] = star_id
                    transaction.update_character(user, 1, serial, character_inventory.encode_character(data))
        self.catalog[1]["param"]["rarity_id"] = star_id

    def test_awakening_refreshes_battle_list_and_party_rates_for_selected_serial(self):
        from game import puzzle_rules
        detail = admin.character_detail(self.path, 1)
        revision = detail["statistics_revision"]
        with self.assertRaises(ValueError):
            admin.update_character_statistics(self.path, 1, {"awake_skill_1": "3"}, revision)
        catalog = character_definitions.load(self.path)
        param = catalog[1]["param"]
        param.update(awake_skill_1=1, awake_skill_2=2, awake_skill_3=3)
        param["em_cnat2"].update(em_cnattypeid=21, em_cnat_cf=1.5)
        result = character_synthesis.synthesize(
            self.path, "one", (1, 0), [(1, 1)], "awake", catalog=catalog)
        expected = [param["em_cnat"], param["em_cnat2"]]
        self.assertEqual(result["new_param"]["skill"], expected)
        units = character_inventory.stock(self.path, "one", catalog)
        self.assertEqual({u["serial_no"]: u["skill"] for u in units}, {0: expected, 2: expected[:1]})
        for serial, rates in ((2, {}), (0, {"xp": 15000})):
            with core.transaction(self.path, CharacterInventoryTransaction) as tx:
                tx.replace_formation("one", 0, [{"id": 1, "sn": serial}])
                tx.select_formation("one", 0)
            with core.transaction(self.path, Activities) as tx:
                self.assertEqual(puzzle_rules.reward_rates(tx, "one", catalog), rates)

    def test_synthesis_returns_current_team_cost_without_changing_awakening_fee(self):
        self.catalog[1]["param"]["cost"] = 17
        result = character_synthesis.synthesize(
            self.path, "one", (1, 0), [(1, 1)], "awake", catalog=self.catalog)
        self.assertEqual(result["new_param"]["param"]["cost"], 17)
        self.assertEqual(result["new_ryo"], 99900)

    @mock.patch("game.character_synthesis.randbelow", lambda _: 99)
    def test_level_awakening_and_persistence(self):
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 1)], "level")
        self.assertEqual((result["new_param"]["lv"], result["new_param"]["exp"], result["new_ryo"]),
                         (5, 600, 99900))
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 2)], "awake")
        awake = result["new_param"]["awake_param"]
        self.assertEqual((awake["lv"], awake["hp_up"], awake["atk_up"], awake["rec_up"]), (1, 5, 5, 5))
        self.assertEqual(result["new_ryo"], 99800)
        stored = character_inventory.stock(self.path, "one", self.catalog)
        self.assertEqual(stored, [result["new_param"]])
        self.assertEqual(len(character_inventory.stock(self.path, "two", self.catalog)), 3)

    def test_saved_inventory_and_synthesis_use_current_level_cap(self):
        self.catalog[1]["param"]["em_maxlv"] = 3
        result = character_synthesis.synthesize(
            self.path, "one", (1, 0), [(1, 1)], "level", catalog=self.catalog)
        updated = result["new_param"]
        self.assertEqual((updated["lv"], updated["param"]["em_maxlv"], updated["exp"]), (3, 3, 219))
        stock = character_inventory.stock(self.path, "one", self.catalog)
        self.assertEqual({unit["param"]["em_maxlv"] for unit in stock}, {3})
        with self.assertRaisesRegex(ValueError, "maximum level"):
            character_synthesis.synthesize(
                self.path, "one", (1, 0), [(1, 2)], "level", catalog=self.catalog)
        self.assertEqual(stock, character_inventory.stock(self.path, "one", self.catalog))

    def test_formation_reads_updated_level_and_awakening(self):
        inventory_fixtures.save_formation(self.path, "one", 0, [{
            "tblId": 0, "slotList": [{"id": 1, "sn": 0}, None, None, None, None],
        }])
        character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 1)], "level")
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 2)], "awake")
        party = character_inventory.equip_data(self.path, "one", self.catalog)
        self.assertEqual(party["equipData"]["tbl_list"][0]["charaList"][0], result["new_param"])

    def test_grace_limits_are_valid_for_client_detail_and_persist_after_reload(self):
        enabled = {key: row["param"]["em_grace_max"] for key, row in self.catalog.items()
                   if row["param"]["em_grace_max"]}
        self.assertTrue(all(enabled[key] == 2 for key in range(1, 41)))
        self.assertEqual((enabled[41], enabled[2968]), (1, 2))
        self.assertFalse(enabled.keys() & {424, 425, 426, 788, 789, 790, 791, 1381, 1385, 3091, 4039, 4040, 4041})
        detail = admin.character_detail(self.path, 1)
        for invalid in (-1, 3, 100, True, 1.5):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                admin.update_characters(self.path, [{"id": 1, "expected": detail["revision"],
                                                     "grace_max": invalid}])
        for limit in (2, None):
            detail = admin.character_detail(self.path, 1)
            catalog, _ = admin.update_characters(self.path, [
                {"id": 1, "expected": detail["revision"], "grace_max": limit}])
            for source in (catalog, character_definitions.load(self.path)):
                self.assertEqual(source[1]["param"]["em_grace_max"], limit or 0)

    def test_grace_check_batches_across_owners_and_checks_last_instance(self):
        from game.character_inventory import check_grace_capacity
        with database.core.transaction(self.path) as db:
            for serial in range(3, 98):
                unit = character_definitions.stock_character(self.catalog, 1, serial, db=seed_db())
                unit["grace_num"] = 2 if serial == 97 else 0
                character_inventory.add_character(CharacterInventoryTransaction(db), "two", 1, serial, unit)
            queries = []
            with trace_sql(db, queries):
                check_grace_capacity(db, 1, 2)
            self.assertEqual(len(queries), 3)
            with self.assertRaisesRegex(ValueError, "below an owned"):
                check_grace_capacity(db, 1, 1)

    def test_duplicate_awakening_opens_slots_but_raccoons_do_not(self):
        detail = admin.character_detail(self.path, 1)
        admin.update_characters(self.path, [{"id": 1, "expected": detail["revision"], "grace_max": 2}])
        self.set_materials([{"chara_id": 2, "rarity": 10}])
        inventory_fixtures.grant(self.path, "one", character_definitions.stock_character(self.catalog, 2, 7, db=seed_db()))
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(2, 7), (1, 1)], "awake")
        self.assertEqual(result["new_param"]["grace_num"], 1)
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 2)], "awake")
        self.assertEqual(result["new_param"]["grace_num"], 2)
        self.assertEqual(result["new_param"]["awake_param"]["lv"], 3)

    def test_friend_draw_settings_consume_only_new_copies_once(self):
        from game import gacha
        from game import restaurant
        with database.core.connect(self.path) as db, db:
            db.add(database.tables.StarterSelections("one", 0))
        fixtures.open_pool(self.path, "friend", [1])
        with core.transaction(self.path, Activities) as tx:
            tx.put("one", "friend", 100)
        detail = admin.character_detail(self.path, 1)
        admin.update_characters(self.path, [{"id": 1, "expected": detail["revision"], "grace_max": 1}])
        self.catalog[1]["param"]["anitama"] = 3
        self.catalog[1]["awake_param"]["sell"] = 234

        def draw(key):
            return gacha.draw(self.path, "one", 1, key, catalog=self.catalog)[0]

        self.assertTrue(character_inventory.update_character_settings(self.path, "one", 1, False, True))
        first = draw("awake")
        self.assertTrue(first["auto_sell_awake_ret"])
        self.assertTrue(character_inventory.update_character_settings(self.path, "one", 1, True, False))
        self.assertTrue(draw("awake")["auto_sell_awake_ret"])
        for _ in range(2):
            self.assertTrue(draw("sell")["auto_sell_awake_ret"])
        self.assertEqual(wallet.balance(self.path, "one"), {"money": 100234, "anitama": 13})
        units = character_inventory.stock(self.path, "one", self.catalog)
        self.assertEqual([(c["serial_no"], c["grace_num"], c["awake_param"]["lv"])
                          for c in units], [(0, 1, 1), (1, 0, 0), (2, 0, 0)])

    def test_grace_is_explicitly_configured_and_per_instance(self):
        detail = admin.character_detail(self.path, 1)
        admin.update_characters(self.path, [{"id": 1, "expected": detail["revision"], "grace_max": None}])
        self.change(1, isGraceSynthesis=True)
        with self.assertRaises(ValueError):
            character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 1)], "grace")
        self.assertEqual(wallet.balance(self.path, "one"), {"money": 100000, "anitama": 10})
        detail = admin.character_detail(self.path, 1)
        admin.update_characters(self.path, [{"id": 1, "expected": detail["revision"], "grace_max": 2}])
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 1)], "grace")
        self.assertEqual(result["new_param"]["grace_num"], 1)
        self.assertEqual(result["new_param"]["param"]["em_grace_max"], 2)
        self.assertEqual(character_inventory.stock(self.path, "two", self.catalog)[0]["grace_num"], 0)
        self.assertEqual(character_inventory.stock(self.path, "one", self.catalog)[1]["grace_num"], 0)
        detail = admin.character_detail(self.path, 1)
        with self.assertRaises(ValueError):
            admin.update_characters(self.path, [{"id": 1, "expected": detail["revision"], "grace_max": 0}])

    def test_invalid_material_and_insufficient_funds_do_not_mutate(self):
        before = character_inventory.stock(self.path, "one", self.catalog)
        fixtures.update_wallet(self.path, "one", 0, 10)
        for target, material in (((1, 0), [(1, 1)]), ((1, 0), [(1, 0)]),
                                 ((1, 0), [(1, 1), (1, 1)]), ((1, 0), [(1, 9)])):
            with self.subTest(target=target, material=material), self.assertRaises((ValueError, LookupError)):
                character_synthesis.synthesize(self.path, "one", target, material, "level")
        self.assertEqual(character_inventory.stock(self.path, "one", self.catalog), before)
        self.assertEqual(wallet.balance(self.path, "one"), {"money": 0, "anitama": 10})

    def test_concurrent_requests_cannot_consume_same_material_twice(self):
        def action(_):
            try:
                character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 1)], "level")
                return "ok"
            except LookupError:
                return "missing"
        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertEqual(sorted(executor.map(action, range(2))), ["missing", "ok"])
        self.assertEqual(wallet.balance(self.path, "one"), {"money": 99900, "anitama": 10})

    def test_concurrent_grace_requests_cannot_exceed_capacity(self):
        detail = admin.character_detail(self.path, 1)
        admin.update_characters(self.path, [{"id": 1, "expected": detail["revision"], "grace_max": 1}])
        self.change(1, isGraceSynthesis=True)
        self.change(2, isGraceSynthesis=True)

        def action(serial):
            try:
                character_synthesis.synthesize(self.path, "one", (1, 0), [(1, serial)], "grace")
                return "ok"
            except ValueError:
                return "full"

        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertEqual(sorted(executor.map(action, (1, 2))), ["full", "ok"])
        stock = character_inventory.stock(self.path, "one", self.catalog)
        self.assertEqual(len(stock), 2)
        self.assertEqual(stock[0]["grace_num"], 1)
        self.assertEqual(wallet.balance(self.path, "one"), {"money": 99900, "anitama": 10})

    def test_unconfigured_capability_preserves_existing_slots_without_opening_more(self):
        character = character_definitions.stock_character(self.catalog, 1, 0, db=seed_db())
        character["grace_num"] = 2
        projected = character_inventory.project_grace_capability(character, None)
        self.assertEqual(projected["param"]["em_grace_max"], 2)
        self.assertEqual(projected["grace_num"], 2)
        with self.assertRaises(ValueError):
            character_inventory.project_grace_capability(character, 1)

    def test_admin_batch_conflict_rolls_back_grace_and_awakening(self):
        detail = admin.character_detail(self.path, 1)
        admin.update_characters(self.path, [{"id": 1, "expected": detail["revision"], "grace_max": 2}])
        rows = inventory_database.instances(self.path, "one")["instances"]
        first, second = rows[:2]
        with self.assertRaises(ValueError):
            inventory_database.update_instances(self.path, "one", [
                {"char_id": 1, "serial_no": first["serial_no"], "expected": first["revision"],
                 "changes": {"grace_num": 1, "awake_lv": 3}},
                {"char_id": 1, "serial_no": second["serial_no"], "expected": "stale",
                 "changes": {"grace_num": 1}},
            ])
        self.assertEqual(inventory_database.instances(self.path, "one")["instances"], rows)

    def test_configured_material_star_limit_and_atomic_consumption(self):
        material = character_definitions.stock_character(self.catalog, 2, 7, db=seed_db())
        inventory_fixtures.grant(self.path, "one", material)
        inventory_fixtures.grant(self.path, "two", material)
        self.set_target_star_id(102)
        with self.assertRaises(ValueError):
            character_synthesis.synthesize(self.path, "one", (1, 0), [(2, 7)], "awake")
        self.set_materials([{"chara_id": 2, "rarity": 1}])
        before = character_inventory.stock(self.path, "one", self.catalog)
        with self.assertRaises(ValueError):
            character_synthesis.synthesize(self.path, "one", (1, 0), [(2, 7)], "awake")
        self.assertEqual(character_inventory.stock(self.path, "one", self.catalog), before)
        self.assertEqual(wallet.balance(self.path, "one"), {"money": 100000, "anitama": 10})
        self.set_materials([{"chara_id": 2, "rarity": 2}])
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(2, 7)], "awake")
        self.assertEqual(result["new_param"]["awake_param"]["lv"], 1)
        self.assertEqual(result["new_ryo"], 99900)
        self.assertNotIn((2, 7), [(row["char_id"], row["serial_no"]) for row in
                         character_inventory.stock(self.path, "one", self.catalog)])
        self.assertIn((2, 7), [(row["char_id"], row["serial_no"]) for row in
                      character_inventory.stock(self.path, "two", self.catalog)])

    def test_special_material_requires_ownership_and_cannot_bypass_protection(self):
        self.set_materials([{"chara_id": 2, "rarity": 10}])
        material = character_definitions.stock_character(self.catalog, 2, 7, db=seed_db())
        inventory_fixtures.grant(self.path, "two", material)
        with self.assertRaises(LookupError):
            character_synthesis.synthesize(self.path, "one", (1, 0), [(2, 7)], "awake")
        material["favorites"] = 1
        inventory_fixtures.grant(self.path, "one", material)
        with self.assertRaises(character_inventory.FavoriteError):
            character_synthesis.synthesize(self.path, "one", (1, 0), [(2, 7)], "awake")
        row = next(row for row in inventory_database.instances(self.path, "one")["instances"]
                   if row["char_id"] == 2)
        inventory_database.update_instances(self.path, "one", [{
            "char_id": 2, "serial_no": 7, "expected": row["revision"],
            "changes": {"favorites": 0, "isGraceSynthesis": True},
        }])
        detail = admin.character_detail(self.path, 1)
        admin.update_characters(self.path, [{"id": 1, "expected": detail["revision"], "grace_max": 1}])
        with self.assertRaises(ValueError):
            character_synthesis.synthesize(self.path, "one", (1, 0), [(2, 7)], "grace")
        self.assertEqual(wallet.balance(self.path, "one"), {"money": 100000, "anitama": 10})
        self.assertEqual(len(inventory_database.instances(self.path, "one")["instances"]), 4)

    def test_dedicated_material_matches_only_its_target(self):
        for char_id in (200001, 200002):
            material = character_definitions.stock_character(self.catalog, char_id, 7, db=seed_db())
            inventory_fixtures.grant(self.path, "one", material)
        with self.assertRaises(ValueError):
            character_synthesis.synthesize(self.path, "one", (1, 0), [(200002, 7)], "awake")
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(200001, 7)], "awake")
        self.assertEqual(result["new_param"]["awake_param"]["lv"], 1)
        self.assertEqual(result["new_ryo"], 99900)

    def test_duplicate_material_definitions_are_rejected(self):
        self.set_materials([{"chara_id": 2, "rarity": 1}, {"chara_id": 2, "rarity": 2}])
        with self.assertRaises(ValueError):
            character_synthesis.load_rules(self.path)

    def test_dedicated_material_respects_client_star_limit(self):
        target = {"char_id": 1, "param": {"rarity_id": 10099}}
        material = {"char_id": 200001}
        rules = character_synthesis.load_rules(seed_db())
        self.assertTrue(synthesis.awake_material_allowed(target, material, rules))
        target["param"]["rarity_id"] = 10100
        self.assertFalse(synthesis.awake_material_allowed(target, material, rules))

    @mock.patch("client.signed_dispatch.OPEN_PATHS", service.IMPLEMENTED_POST_PATHS)
    def test_isolated_character_page_exposes_configured_materials(self):
        self.set_materials([{"chara_id": 2, "rarity": 3}])
        handler = SimpleNamespace(
            server=SimpleNamespace(db=self.path, original_config=(b"cipher", b"key", 63000),
                                   character_catalog=self.catalog),
            path=service.CHARACTER_PAGE_PATH,
            signed_protocol_available=lambda: True, require_starter_inventory=lambda *_: True,
            respond=mock.Mock(), original_response=mock.Mock())
        handler.request_body = b"x"
        handler.headers = Message()
        handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
        handler.headers["Content-Length"] = "1"
        payload = {"user_id": "one", "session_id": "s", "device_id": "d"}
        with mock.patch.object(account_handler.wire_protocol, "decode_signed_form", return_value=payload), \
                mock.patch.object(account_handler.service, "response", side_effect=lambda config, data: data):
            account_handler.AccountHandler.signed_protocol_post(handler)
        self.assertEqual(handler.original_response.call_args.args[0]["awakeRaccoonDog"],
                         [{"chara_id": 2, "rarity": 3}])

    @mock.patch("client.signed_dispatch.OPEN_PATHS", service.IMPLEMENTED_POST_PATHS)
    def test_isolated_signed_awakening_consumes_mixed_materials(self):
        self.set_materials([{"chara_id": 2, "rarity": 3}])
        inventory_fixtures.grant(self.path, "one", character_definitions.stock_character(self.catalog, 2, 7, db=seed_db()))
        handler = SimpleNamespace(
            server=SimpleNamespace(db=self.path, original_config=(b"cipher", b"key", 63000)),
            path=service.CHARACTER_AWAKE_SYNTHESIS_PATH,
            signed_protocol_available=lambda: True, respond=mock.Mock(), original_response=mock.Mock())
        handler.request_body = b"x"
        handler.headers = Message()
        handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
        handler.headers["Content-Length"] = "1"
        payload = {"user_id": "one", "session_id": "s", "device_id": "d", "synth_json": json.dumps({
            "char_id": 1, "serial_no": 0,
            "material": [{"char_id": 1, "serial_no": 1}, {"char_id": 2, "serial_no": 7}],
        })}
        with mock.patch.object(account_handler.wire_protocol, "decode_signed_form", return_value=payload), \
                mock.patch.object(account_handler.service, "response", side_effect=lambda config, data: data):
            account_handler.AccountHandler.signed_protocol_post(handler)
        result = handler.original_response.call_args.args[0]
        self.assertEqual(result["new_param"]["awake_param"]["lv"], 2)
        self.assertEqual(result["new_ryo"], 99800)
        self.assertEqual(len(inventory_database.instances(self.path, "one")["instances"]), 2)

    def test_original_experience_tables_and_material_preview(self):
        data = character_synthesis.level_data(self.catalog, self.path)
        tables = {r["em_uptableid"]: r["exp_array"] for r in data["lvupNew"]}
        rates = {r["rarity_id"]: r for r in data["rarity"]}

        def step(star, level):
            values = tables[rates[star]["em_uptableid"]]
            return values[level - 1] - (values[level - 2] if level > 1 else -1)

        for star in (3, 4):
            self.assertEqual(step(star, 1), 101)
        for star in (5, 6, 7):
            self.assertEqual(step(star, 1), 201)
        self.assertEqual(step(4, 8), 220)
        self.assertEqual(step(5, 3), 320)
        self.assertEqual(step(5, 30), 1220)
        self.assertEqual(step(105, 10), 270)
        self.assertEqual(rates[5]["em_getexprate"], 0.5)
        self.assertEqual(rates[105]["em_getexprate"], 0.1)
        self.assertEqual(rates[105]["em_base_exp"], 9000)

    @mock.patch("game.character_synthesis.randbelow", lambda _: 99)
    def test_leveled_cat_and_same_attribute_material_match_client_preview(self):
        with core.transaction(self.path, CharacterInventoryTransaction) as tx:
            grants = character_inventory.GrantBatch(tx, "one", self.catalog)
            target = grants.grant(3, level=1)
            cat = grants.grant(426, level=10)
            soldier = grants.grant(21, level=4)
        self.assertEqual((cat["exp"], soldier["exp"]), (1529, 354))
        result = character_synthesis.synthesize(
            self.path, "one", (3, target["serial_no"]),
            [(426, cat["serial_no"]), (21, soldier["serial_no"])], "level", catalog=self.catalog)
        self.assertEqual((result["new_param"]["exp"], result["new_param"]["lv"]), (9567, 18))
        saved = next(u for u in character_inventory.stock(self.path, "one", self.catalog) if u["char_id"] == 3)
        self.assertEqual(saved["exp"], 9567)
        self.assertEqual(saved["lv"], 18)

    def test_level_table_matches_cumulative_rule(self):
        data = character_synthesis.level_data(self.catalog, self.path)
        rules = numeric_rules.load_character_progression(self.path)
        for level in (2, 3, 100):
            self.assertEqual(data["lvupNew"][0]["exp_array"][level - 2] + 1,
                             character_cumulative_experience_for_level(level, rules, 101))

    @mock.patch("client.signed_dispatch.OPEN_PATHS", service.IMPLEMENTED_POST_PATHS)
    @mock.patch("game.character_synthesis.randbelow", lambda _: 99)
    def test_isolated_signed_handler_uses_synthesis_path_without_listener(self):
        handler = SimpleNamespace(
            server=SimpleNamespace(db=self.path, original_config=(b"cipher", b"key", 63000)),
            path=service.CHARACTER_SYNTHESIS_PATH,
            signed_protocol_available=lambda: True, respond=mock.Mock(), original_response=mock.Mock())
        handler.request_body = b"x"
        handler.headers = Message()
        handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
        handler.headers["Content-Length"] = "1"
        payload = {"user_id": "one", "session_id": "s", "device_id": "d", "synth_json": json.dumps({
            "char_id": 1, "serial_no": 0, "material": [{"char_id": 1, "serial_no": 1}]})}
        with mock.patch.object(account_handler.wire_protocol, "decode_signed_form", return_value=payload), \
                mock.patch.object(account_handler.service, "response", side_effect=lambda config, data: data):
            account_handler.AccountHandler.signed_protocol_post(handler)
        # 三星基础 400，同属性 1.5 倍。与同一存档的直接合成一致。
        result = handler.original_response.call_args.args[0]["new_param"]
        self.assertEqual((result["exp"], result["lv"]), (600, 5))


if __name__ == "__main__":
    unittest.main()
