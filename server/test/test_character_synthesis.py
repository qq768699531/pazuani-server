import copy
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import app
import character_definitions
import character_inventory
import character_synthesis
import database
import definition_database
import service
from admin import database as admin
from admin import inventory_database
from . import fixtures


class SynthesisTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "game.sqlite"
        definition_database.initialize(self.path)
        fixtures.create_saves(self.path, [("one", 1), ("two", 1)])
        character_inventory.initialize(self.path)
        database.initialize_wallets(self.path)
        for user in ("one", "two"):
            fixtures.insert_wallet(self.path, user, 100000, 10)
        self.catalog = character_definitions.load(self.path)
        for user in ("one", "two"):
            for serial in range(3):
                character = character_definitions.stock_character(self.catalog, 1, serial)
                character_inventory.grant(self.path, user, character)

    def change(self, serial, **changes):
        records = inventory_database.instances(self.path, "one")["instances"]
        row = next(row for row in records if row["serial_no"] == serial)
        return inventory_database.update_instances(self.path, "one", [{
            "char_id": 1, "serial_no": serial, "expected": row["revision"], "changes": changes,
        }])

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

    def test_grace_is_explicitly_configured_and_per_instance(self):
        self.change(1, isGraceSynthesis=True)
        with self.assertRaises(ValueError):
            character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 1)], "grace")
        self.assertEqual(database.read_wallet_balance(self.path, "one"), (100000, 10))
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
        self.assertEqual(database.read_wallet_balance(self.path, "one"), (0, 10))

    def test_concurrent_requests_cannot_consume_same_material_twice(self):
        def action(_):
            try:
                character_synthesis.synthesize(self.path, "one", (1, 0), [(1, 1)], "level")
                return "ok"
            except LookupError:
                return "missing"
        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertEqual(sorted(executor.map(action, range(2))), ["missing", "ok"])
        self.assertEqual(database.read_wallet_balance(self.path, "one"), (99900, 10))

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
        self.assertEqual(database.read_wallet_balance(self.path, "one"), (99900, 10))

    def test_unconfigured_capability_preserves_existing_slots_without_opening_more(self):
        character = character_definitions.stock_character(self.catalog, 1, 0)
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

    def test_level_table_matches_cumulative_rule(self):
        data = character_synthesis.level_data(self.catalog)
        rules = __import__("numeric_rules").load_character_progression()
        for level in (2, 3, 100):
            self.assertEqual(data["lvupNew"][0]["exp_array"][level - 2] + 1,
                             __import__("numeric_rules").character_cumulative_experience_for_level(
                                 level, rules, 101))

    def test_signed_handler_uses_synthesis_path_without_listener(self):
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
        with mock.patch.object(app.wire_protocol, "decode_signed_form", return_value=payload), \
                mock.patch.object(app.service, "response", side_effect=lambda config, data: data):
            app.AccountHandler.signed_protocol_post(handler)
        self.assertEqual(handler.original_response.call_args.args[0]["new_param"]["lv"], 2)


if __name__ == "__main__":
    unittest.main()
