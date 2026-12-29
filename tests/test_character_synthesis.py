import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from tests.fixtures import trace_sql
from tests.mysql_instance import seed_db, test_db
from email.message import Message
from types import SimpleNamespace
from unittest import mock

from game import account_handler
from game import account_server
from game import character_definitions
from game import character_inventory
from game import character_synthesis
from game.domain import synthesis
import database
import database.character
import database.player
import database.wallet
from database import definitions as definition_database
from game import service
from database import admin_definitions as admin
from database import admin_inventory as inventory_database
from . import fixtures
from tests.test_simulated_routes import SignedRequestCase


class SynthesisLimitTests(SignedRequestCase):
    placeholder_defaults = False

    @mock.patch("game.character_synthesis.randbelow", lambda _: 99)
    def test_same_attribute_chain_cannot_pass_excess_experience_through_max_level_units(self):
        self.catalog = character_definitions.load(self.db)
        character_inventory.acquire_starter(self.db, "8", 0, 1, self.catalog)
        database.player.mark_tutorial_complete(self.db, "8")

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

        # Level 10 starts at sum(100 + 10*i + i*i for i in range(9)).
        self.assertEqual(experience, [150, 375, 712, 1218, 1464, 1464])
        saved = self.post("request_stock", "8", session_id="resumed")["stock_array"]
        soldier, = [unit for unit in saved if unit["char_id"] == 21]
        self.assertEqual((soldier["lv"], soldier["exp"]), (10, 1464))
        self.assertEqual(feed((1, 0), previous)["exp"], 2346)


class SynthesisTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = test_db(directory.name)
        fixtures.create_saves(self.path, [("one", 1), ("two", 1)])
        character_inventory.initialize(self.path)
        database.wallet.initialize_wallets(self.path)
        for user in ("one", "two"):
            fixtures.insert_wallet(self.path, user, 100000, 10)
        self.catalog = character_definitions.load(self.path)
        for user in ("one", "two"):
            for serial in range(3):
                character = character_definitions.stock_character(self.catalog, 1, serial, db=seed_db())
                character_inventory.grant(self.path, user, character)

    def change(self, serial, **changes):
        records = inventory_database.instances(self.path, "one")["instances"]
        row = next(row for row in records if row["serial_no"] == serial)
        return inventory_database.update_instances(self.path, "one", [{
            "char_id": 1, "serial_no": serial, "expected": row["revision"], "changes": changes,
        }])

    def set_materials(self, materials):
        rules = definition_database.read_rules(self.path, "character_synthesis_rules")
        rules["awakening_materials"] = materials
        definition_database.save_rules(self.path, "character_synthesis_rules", rules)

    def set_target_star_id(self, star_id):
        with database.character.character_inventory_transaction(self.path, write=True) as transaction:
            for user in ("one", "two"):
                for serial in range(3):
                    data = transaction.synthesis_character(user, 1, serial)
                    data["param"]["rarity_id"] = star_id
                    transaction.synthesis_update_character(user, 1, serial, character_inventory._encode_character(data))
            transaction.commit()
        self.catalog[1]["param"]["rarity_id"] = star_id

    def test_awakening_refreshes_battle_list_and_party_rates_for_selected_serial(self):
        from database import activities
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
        units = character_inventory.stock(self.path, "one", catalog)["stock_array"]
        self.assertEqual({u["serial_no"]: u["skill"] for u in units}, {0: expected, 2: expected[:1]})
        for serial, rates in ((2, {}), (0, {"xp": 15000})):
            with database.character.character_inventory_transaction(self.path, write=True) as tx:
                tx.replace_formation("one", 0, [{"id": 1, "sn": serial}])
                tx.select_formation("one", 0)
                tx.commit()
            with activities.transaction(self.path) as tx:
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
                         (2, 150, 99900))
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 2)], "awake")
        self.assertEqual(result["new_param"]["awake_param"]["lv"], 1)
        self.assertEqual(result["new_param"]["awake_param"]["hp_up"], 105)
        self.assertEqual(result["new_ryo"], 99800)
        character_inventory.initialize(self.path)
        stored = character_inventory.stock(self.path, "one", self.catalog)["stock_array"]
        self.assertEqual(stored, [result["new_param"]])
        self.assertEqual(len(character_inventory.stock(self.path, "two", self.catalog)["stock_array"]), 3)

    def test_formation_reads_updated_level_and_awakening(self):
        character_inventory.save_formation(self.path, "one", 0, [{
            "tblId": 0, "slotList": [{"id": 1, "sn": 0}, None, None, None, None],
        }])
        character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 1)], "level")
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 2)], "awake")
        party = character_inventory.equip_data(self.path, "one", self.catalog)
        self.assertEqual(party["equipData"]["tbl_list"][0]["charaList"][0], result["new_param"])

    def test_grace_limits_are_valid_for_client_detail_and_persist_after_reload(self):
        enabled = {key: row["param"]["em_grace_max"] for key, row in self.catalog.items()
                   if row["param"]["em_grace_max"]}
        self.assertEqual(enabled, dict.fromkeys(range(1, 41), 2))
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
        from database.inventory import check_grace_capacity, _add_character
        with database.core._write_transaction(self.path) as db:
            for serial in range(3, 98):
                unit = character_definitions.stock_character(self.catalog, 1, serial, db=seed_db())
                unit["grace_num"] = 2 if serial == 97 else 0
                _add_character(db, "two", 1, serial, unit)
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
        character_inventory.grant(self.path, "one", character_definitions.stock_character(self.catalog, 2, 7, db=seed_db()))
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(2, 7), (1, 1)], "awake")
        self.assertEqual(result["new_param"]["grace_num"], 1)
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 2)], "awake")
        self.assertEqual(result["new_param"]["grace_num"], 2)
        self.assertEqual(result["new_param"]["awake_param"]["lv"], 3)

    def test_friend_draw_settings_consume_only_new_copies_once(self):
        from game import gacha
        from game import restaurant
        restaurant.initialize(self.path)
        with database.core.connect(self.path) as db, db:
            db.execute(database.core._sql("create_starter_selection"), ("one", 0))
        gacha.initialize(self.path)
        from database import activities
        fixtures.open_pool(self.path, "friend", [1])
        with activities.transaction(self.path) as tx:
            tx.put("one", "friend", 100)
        detail = admin.character_detail(self.path, 1)
        admin.update_characters(self.path, [{"id": 1, "expected": detail["revision"], "grace_max": 1}])
        self.catalog[1]["param"].update(em_money=234, anitama=3)

        def draw(key):
            return gacha.draw(self.path, "one", 1, key, catalog=self.catalog, random_pool=True)[0]

        self.assertTrue(database.character.update_character_settings(self.path, "one", 1, False, True))
        first = draw("awake")
        self.assertTrue(first["auto_sell_awake_ret"])
        self.assertTrue(database.character.update_character_settings(self.path, "one", 1, True, False))
        self.assertTrue(draw("awake")["auto_sell_awake_ret"])
        for _ in range(2):
            self.assertTrue(draw("sell")["auto_sell_awake_ret"])
        self.assertEqual(database.wallet.read_wallet_balance(self.path, "one"), (100234, 13))
        units = character_inventory.stock(self.path, "one", self.catalog)["stock_array"]
        self.assertEqual([(c["serial_no"], c["grace_num"], c["awake_param"]["lv"])
                          for c in units], [(0, 1, 1), (1, 0, 0), (2, 0, 0)])

    def test_grace_is_explicitly_configured_and_per_instance(self):
        detail = admin.character_detail(self.path, 1)
        admin.update_characters(self.path, [{"id": 1, "expected": detail["revision"], "grace_max": None}])
        self.change(1, isGraceSynthesis=True)
        with self.assertRaises(ValueError):
            character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 1)], "grace")
        self.assertEqual(database.wallet.read_wallet_balance(self.path, "one"), (100000, 10))
        detail = admin.character_detail(self.path, 1)
        admin.update_characters(self.path, [{"id": 1, "expected": detail["revision"], "grace_max": 2}])
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 1)], "grace")
        self.assertEqual(result["new_param"]["grace_num"], 1)
        self.assertEqual(result["new_param"]["param"]["em_grace_max"], 2)
        self.assertEqual(character_inventory.stock(self.path, "two", self.catalog)["stock_array"][0]["grace_num"], 0)
        self.assertEqual(character_inventory.stock(self.path, "one", self.catalog)["stock_array"][1]["grace_num"], 0)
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
        self.assertEqual(database.wallet.read_wallet_balance(self.path, "one"), (0, 10))

    def test_concurrent_requests_cannot_consume_same_material_twice(self):
        def action(_):
            try:
                character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 1)], "level")
                return "ok"
            except LookupError:
                return "missing"
        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertEqual(sorted(executor.map(action, range(2))), ["missing", "ok"])
        self.assertEqual(database.wallet.read_wallet_balance(self.path, "one"), (99900, 10))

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
        stock = character_inventory.stock(self.path, "one", self.catalog)["stock_array"]
        self.assertEqual(len(stock), 2)
        self.assertEqual(stock[0]["grace_num"], 1)
        self.assertEqual(database.wallet.read_wallet_balance(self.path, "one"), (99900, 10))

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
        character_inventory.grant(self.path, "one", material)
        character_inventory.grant(self.path, "two", material)
        self.set_target_star_id(102)
        with self.assertRaises(ValueError):
            character_synthesis.synthesize(self.path, "one", (1, 0), [(2, 7)], "awake")
        self.set_materials([{"chara_id": 2, "rarity": 1}])
        before = character_inventory.stock(self.path, "one", self.catalog)
        with self.assertRaises(ValueError):
            character_synthesis.synthesize(self.path, "one", (1, 0), [(2, 7)], "awake")
        self.assertEqual(character_inventory.stock(self.path, "one", self.catalog), before)
        self.assertEqual(database.wallet.read_wallet_balance(self.path, "one"), (100000, 10))
        self.set_materials([{"chara_id": 2, "rarity": 2}])
        result = character_synthesis.synthesize(self.path, "one", (1, 0), [(2, 7)], "awake")
        self.assertEqual(result["new_param"]["awake_param"]["lv"], 1)
        self.assertEqual(result["new_ryo"], 99900)
        self.assertNotIn((2, 7), [(row["char_id"], row["serial_no"]) for row in
                         character_inventory.stock(self.path, "one", self.catalog)["stock_array"]])
        self.assertIn((2, 7), [(row["char_id"], row["serial_no"]) for row in
                      character_inventory.stock(self.path, "two", self.catalog)["stock_array"]])

    def test_special_material_requires_ownership_and_cannot_bypass_protection(self):
        self.set_materials([{"chara_id": 2, "rarity": 10}])
        material = character_definitions.stock_character(self.catalog, 2, 7, db=seed_db())
        character_inventory.grant(self.path, "two", material)
        with self.assertRaises(LookupError):
            character_synthesis.synthesize(self.path, "one", (1, 0), [(2, 7)], "awake")
        material["favorites"] = 1
        character_inventory.grant(self.path, "one", material)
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
        self.assertEqual(database.wallet.read_wallet_balance(self.path, "one"), (100000, 10))
        self.assertEqual(len(inventory_database.instances(self.path, "one")["instances"]), 4)

    def test_dedicated_material_matches_only_its_target(self):
        for char_id in (200001, 200002):
            material = character_definitions.stock_character(self.catalog, char_id, 7, db=seed_db())
            character_inventory.grant(self.path, "one", material)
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

    @mock.patch("game.signed_dispatch.OPEN_PATHS", service.IMPLEMENTED_POST_PATHS)
    def test_isolated_character_page_exposes_configured_materials(self):
        self.set_materials([{"chara_id": 2, "rarity": 3}])
        handler = SimpleNamespace(
            server=SimpleNamespace(db=self.path, original_config=(b"cipher", b"key", 63000),
                                   character_inventory_enabled=True, character_catalog=self.catalog),
            path=service.CHARACTER_PAGE_PATH,
            signed_protocol_available=lambda: True, prepare_starter_inventory=lambda *_: True,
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

    @mock.patch("game.signed_dispatch.OPEN_PATHS", service.IMPLEMENTED_POST_PATHS)
    def test_isolated_signed_awakening_consumes_mixed_materials(self):
        self.set_materials([{"chara_id": 2, "rarity": 3}])
        character_inventory.grant(self.path, "one", character_definitions.stock_character(self.catalog, 2, 7, db=seed_db()))
        handler = SimpleNamespace(
            server=SimpleNamespace(db=self.path, original_config=(b"cipher", b"key", 63000),
                                   character_inventory_enabled=True),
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

    def test_level_table_matches_cumulative_rule(self):
        data = character_synthesis.level_data(self.catalog, self.path)
        rules = __import__("game.numeric_rules", fromlist=["numeric_rules"]).load_character_progression(self.path)
        for level in (2, 3, 100):
            self.assertEqual(data["lvupNew"][0]["exp_array"][level - 2] + 1,
                             __import__("game.numeric_rules", fromlist=["numeric_rules"]).character_cumulative_experience_for_level(
                                 level, rules, 101))

    @mock.patch("game.signed_dispatch.OPEN_PATHS", service.IMPLEMENTED_POST_PATHS)
    @mock.patch("game.character_synthesis.randbelow", lambda _: 99)
    def test_isolated_signed_handler_uses_synthesis_path_without_listener(self):
        handler = SimpleNamespace(
            server=SimpleNamespace(db=self.path, original_config=(b"cipher", b"key", 63000),
                                   character_inventory_enabled=True),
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
        self.assertEqual(handler.original_response.call_args.args[0]["new_param"]["lv"], 2)


if __name__ == "__main__":
    unittest.main()
