import base64
import copy
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from tests import inventory_fixtures, player_fixtures
from tools import initial_data
from database.core import StorageConflict
from tests.mysql_instance import test_db
from email.message import Message
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from web import account_handler
from game import character_inventory as inventory
from game.domain.numeric_rules import MAX_CLIENT_INT
import database
from admin import pools as pool_forms
import database.activities
import database.character
import database.core
import database.gacha
from game import character_definitions, gacha
from client import service
from client import wire_protocol
from . import fixtures


class GachaTests(unittest.TestCase):
    def test_new_server_free_order_lineups_and_one_current_medal_type(self):
        expected = {"sengoku": {7993: 5, 8220: 5, 8221: 6, 8900: 7, 9190: 6, 9220: 6, 9221: 7},
                    "stepup": {7239: 7, 8800: 7, 9171: 7, 9491: 7, 9495: 5, 9496: 6, 9497: 7, 9547: 7}}
        catalog = {key: {"star_level": stars, "model_id": key, "param": {"rarity_id": stars},
                         "awake_param": {}} for roster in (*initial_data.GUIDE_POOLS.values(), *expected.values())
                   for key, stars in roster.items()}
        fixtures.seed_guide_pools(self.db, catalog, startup=True)
        configs = database.gacha.configs(self.db)
        for kind, roster in {**expected, "sengoku10": expected["sengoku"],
                             **{k: initial_data.GUIDE_POOLS[k] for k in ("rare", "wonder", "tough_medal")}}.items():
            self.assertTrue(configs[kind].enabled, kind)
            entries = database.gacha.pools_for(self.db, kind)["entries"]
            self.assertEqual({row["id"]: row["weight"] for row in entries}, dict.fromkeys(roster, 1))
        self.assertTrue(configs["rare_10"].enabled)
        self.assertFalse(configs["medal"].enabled)
        self.assertFalse(configs["box"].enabled)
        self.assertFalse(configs["absolute"].enabled)
        self.assertEqual([r["id"] for r in database.gacha.pools_for(self.db, "friend")["entries"]], [7])

    def test_guide_rosters_require_complete_definitions_and_preserve_edits(self):
        catalog = {key: {"star_level": stars, "model_id": key, "param": {}, "awake_param": {}}
                   for roster in initial_data.GUIDE_POOLS.values() for key, stars in roster.items()}
        original = database.gacha.pools_for(self.db, "friend")
        catalog[1038]["resource_only"] = True
        fixtures.seed_guide_pools(self.db, catalog)
        self.assertEqual(database.gacha.pools_for(self.db, "gold")["entries"], [])
        del catalog[1038]["resource_only"]
        fixtures.seed_guide_pools(self.db, catalog)
        fixtures.seed_guide_pools(self.db, catalog)
        self.assertEqual(database.gacha.pools_for(self.db, "friend"), original)
        for kind, count in (("black", 6), ("silver", 6), ("gold", 6), ("wonder", 15), ("rare", 14), ("rare_10", 14),
                            ("medal", 13), ("tough_medal", 13)):
            state = database.gacha.pools_for(self.db, kind)
            self.assertEqual(state["revision"], 1)
            self.assertFalse(database.gacha.configs(self.db)[kind].enabled)
            entries = state["entries"]
            self.assertEqual(len(entries), count)
            self.assertEqual({row["weight"] for row in entries}, {1})
            if kind in database.gacha.MEDAL_POOLS:
                ids = {entry["id"] for entry in entries}
                self.assertEqual(791 in ids, kind == "tough_medal")
                self.assertEqual(1385 in ids, kind == "medal")
            if kind == "gold":
                self.assertIn({"id": 1038, "weight": 1}, entries)

    def setUp(self):
        import tempfile
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = test_db(directory.name)
        fixtures.create_saves(self.db, [("a", 7), ("b", 7), ("empty", 8)])
        from .test_character_definitions import definition, parse_rows
        self.catalog = parse_rows([definition(7, 42)])
        fixtures.publish_rarities(self.db, self.catalog)
        fixtures.open_pool(self.db, "friend", [7])
        with database.activities.transaction(self.db) as tx:
            for user in ("a", "b"):
                tx.put(user, "friend", 20000)
        self.starter = {
            "char_id": 7, "serial_no": 0, "lv": 30, "exp": 123,
            "param": {"rarity_id": self.catalog[7]["param"]["rarity_id"], "em_id": 7, "em_name": "既有角色", "model_id": 42,
                      "em_spat": {}, "em_cnat": {}, "em_cnat2": {},
                      "detail": {"known": [1, 2]}},
            "awake_param": {"level": 9}, "grace": [3], "skill": [4],
            "favorite": True, "equipment": [5], "unknown_instance_state": 6,
        }
        inventory_fixtures.initialize_starter_inventory(self.db, "a", self.starter)
        inventory_fixtures.grant(self.db, "b", self.starter)

    def draw(self, *args):
        return gacha.draw(self.db, *args, catalog=self.catalog)

    def test_native_pool_version_and_shared_roster(self):
        def read(kind):
            return pool_forms.pool_form(self.db, kind, {7})

        def save(row, **changes):
            return pool_forms.edit_pool(self.db, row["kind"], row["form_revision"], changes, {7})

        ten = read("rare_10")
        entries = [dict(id=7, weight=9)]
        single = save(read("rare"), entries=entries, enabled=True)
        with self.assertRaisesRegex(ValueError, "changed"):
            save(ten, enabled=True)
        ten = save(read("rare_10"), enabled=True)
        self.assertEqual(ten["entries"], entries)
        with self.assertRaises(ValueError):
            save(ten, entries=[], starts_at=3, ends_at=2)
        self.assertEqual(read("rare_10"), ten)
        self.assertEqual(read("rare"), single)
        save(ten, entries=[])
        self.assertFalse(read("rare")["enabled"])
        self.assertFalse(read("rare_10")["enabled"])
        self.assertFalse(read("rare")["entries"])

    def test_native_pool_switch_requires_current_confirmation(self):
        def read(kind):
            return pool_forms.pool_form(self.db, kind, {7})

        def save(row, **changes):
            return pool_forms.edit_pool(self.db, row["kind"], row["form_revision"], changes, {7})

        entries = [dict(id=7, weight=1)]
        box = save(read("box"), entries=entries, enabled=True)
        medal = save(read("medal"), entries=entries)
        with self.assertRaises(ValueError):
            save(medal, enabled=True)
        new_box = save(box, title="New title")
        with self.assertRaisesRegex(ValueError, "changed"):
            save(medal, enabled=True, confirm_switch=True)
        self.assertEqual(read("box"), new_box)
        save(read("medal"), enabled=True, confirm_switch=True)
        self.assertFalse(read("box")["enabled"])
        self.assertTrue(read("medal")["enabled"])

    def _check_empty_pool(self, path, kind):
        self.assertEqual(database.gacha.pools_for(path, kind), dict(revision=0, entries=[]))
        config = pool_forms.gacha_config(path, kind)
        self.assertFalse(config["values"]["enabled"])
        self.assertTrue(config["empty"])
        with self.assertRaisesRegex(ValueError, "卡池为空"):
            pool_forms.update_gacha_config(path, dict(enabled=True), config["revision"], kind)
        fixtures.open_pool(path, kind, [7])
        opened = pool_forms.gacha_config(path, kind)
        self.assertTrue(opened["values"]["enabled"])
        empty = []
        database.gacha.save_pools(path, kind, empty, 1, set())
        self.assertEqual(database.gacha.pools_for(path, kind)["entries"], empty)
        self.assertFalse(pool_forms.gacha_config(path, kind)["values"]["enabled"])
        with self.assertRaisesRegex(ValueError, "changed since"):
            pool_forms.update_gacha_config(path, dict(enabled=True), opened["revision"], kind)

    def test_empty_pools_close_and_cannot_be_enabled(self):
        with tempfile.TemporaryDirectory() as root:
            path = test_db(root)
            for kind in database.gacha.POOL_KINDS:
                if kind == "rare_10":
                    continue  # Same roster and revision as rare.
                with self.subTest(kind=kind):
                    self._check_empty_pool(path, kind)

    def test_deleted_pools_stay_deleted_and_step_ids_are_never_reused(self):
        for kind in database.gacha.POOL_KINDS:
            database.gacha.delete_pool(self.db, kind)
        self.assertEqual(database.gacha.configs(self.db), {})
        self.assertFalse(gacha.parameters(self.db)["gachaPossible"])
        self.assertEqual(database.gacha.create_pool(self.db, "春")["kind"], "stepup4")
        for kind in ("boss", "box"):
            database.gacha.create_pool(self.db, kind, kind)
            revision = database.gacha.pools_for(self.db, kind)["revision"]
            if kind == "box":
                with self.assertRaises(ValueError):
                    database.gacha.save_pools(self.db, kind, [dict(id=1, weight=2)], revision, {1})
            else:
                database.gacha.save_pools(self.db, kind, [dict(id=1, weight=2)], revision, {1})

    def test_friend_pool_revision_validation_and_retry(self):
        from .test_character_definitions import definition, parse_rows
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = test_db(directory.name)
        fixtures.create_saves(path, [("a", 7)])
        catalog = parse_rows([definition(7, 42), definition(9, 77, 9)])
        fixtures.publish_rarities(path, catalog)
        inventory_fixtures.initialize_starter_inventory(path, "a", self.starter)
        roster = [{"id": 9, "weight": 3}, {"id": 7, "weight": 1}]
        saved = database.gacha.save_pools(path, "friend", roster, 0, {7, 9})
        from admin import pools as pool_forms
        current = pool_forms.gacha_config(path)
        pool_forms.update_gacha_config(path, dict(enabled=True), current["revision"])
        with database.activities.transaction(path) as tx:
            tx.put("a", "friend", 1000)
        self.assertEqual(database.gacha.pools_for(path, "friend"), saved)
        with self.assertRaises(ValueError):
            database.gacha.save_pools(path, "friend", [], 0, set())
        for entries in ([{"id": 8, "weight": 1}], [{"id": 7, "weight": True}],
                        [{"id": 7, "weight": 0}], roster * 2):
            with self.assertRaises(ValueError):
                database.gacha.save_pools(path, "friend", entries, 1, {7, 9})
        self.assertEqual(database.gacha.pools_for(path, "friend"), saved)
        with patch.object(gacha.random, "choices", return_value=[9]) as choose:
            result = gacha.draw(path, "a", 1, "retry", catalog=catalog)
            choose.assert_called_once_with([7, 9], weights=[1, 3], k=1)
        roster.pop(0)
        database.gacha.save_pools(path, "friend", roster, 1, {7, 9})
        self.assertEqual(gacha.draw(path, "a", 1, "retry", catalog=catalog), result)
        self.assertEqual({x["char_id"] for x in gacha.draw(
            path, "a", 10, "new", catalog=catalog)}, {7})
        with self.assertRaises(LookupError):
            gacha.draw(path, "a", 1, "empty", catalog={9: catalog[9]})


    def test_draw_persists_clean_instances_and_preserves_formation_and_other_user(self):
        formation = inventory.equip_data(self.db, "a")
        other = inventory.stock(self.db, "b")
        result = self.draw("a", 10)
        self.assertEqual([x["serial_no"] for x in result], list(range(1, 11)))
        expected = character_definitions.stock_character(self.catalog, 7, db=self.db)["param"]
        expected["em_grace_max"] = 2
        for character in result:
            self.assertEqual((character["char_id"], character["lv"], character["exp"]), (7, 1, 0))
            self.assertEqual(character["param"], expected)
            self.assertTrue(character["new_flag"])
        stored = inventory.stock(self.db, "a")
        self.assertEqual(stored[0], self.starter)
        self.assertEqual([unit["serial_no"] for unit in stored[1:]], list(range(1, 11)))
        self.assertEqual(inventory.stock(self.db, "b"), other)
        self.assertEqual(inventory.equip_data(self.db, "a"), formation)
        result[0]["param"]["em_spat"]["em_geo"] = 99
        self.assertEqual(result[1]["param"], expected)
        self.assertNotEqual(inventory.stock(self.db, "a")[1]["param"]["em_spat"]["em_geo"], 99)

    def test_concurrent_draws_allocate_unique_serials(self):
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(lambda _: self.draw("a", 10), range(12)))
        serials = [character["serial_no"] for batch in results for character in batch]
        self.assertEqual(sorted(serials), list(range(1, 121)))
        self.assertEqual(inventory.count(self.db, "a"), 121)
        self.assertEqual(inventory.stock(self.db, "b"), [self.starter])

    def test_request_id_retries_are_atomic_and_user_scoped(self):
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(
                lambda _: self.draw("a", 10, "request-1"), range(12)))
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(inventory.count(self.db, "a"), 11)
        self.assertEqual(self.draw("a", 10, "request-1"), results[0])
        with self.assertRaises(gacha.RequestConflict):
            self.draw("a", 1, "request-1")
        self.assertEqual(self.draw("b", 1, "request-1")[0]["serial_no"], 1)
        self.assertEqual(inventory.count(self.db, "a"), 11)

    def test_instance_extensions_roundtrip_with_order_and_scalar_types(self):
        extra = copy.deepcopy(self.starter)
        extra["serial_no"] = 3
        extra["uid"] = 2 ** 64 - 1
        extra["grace"] = [{"id": 8, "nested": [None, True, 2 ** 70, -0.0, {}, []]}]
        extra["skill"] = [{"id": 9}, {}, ["x", False]]
        extra[""] = {"x/y": {"~": "武将"}, "empty": [], "zero": -0.0}
        self.assertTrue(inventory_fixtures.grant(self.db, "a", extra))
        actual = inventory.stock(self.db, "a")[1]
        self.assertEqual(actual["uid"], 42)
        extra["uid"] = extra["param"]["model_id"]
        self.assertEqual(json.dumps(actual, ensure_ascii=False), json.dumps(extra, ensure_ascii=False))
        self.assertEqual(inventory.stock(self.db, "b"), [self.starter])
        with database.core.connect(self.db) as db:
            columns = {row[0] for row in db.execute("SHOW COLUMNS FROM character_instances")}
            self.assertNotIn("data", columns)
            self.assertGreater(db.execute("SELECT COUNT(*) FROM character_instance_nodes").fetchone()[0], 0)
        with self.assertRaises(ValueError):
            inventory_fixtures.grant(self.db, "a", {**extra, "serial_no": 4, "bad": float("nan")})
        self.assertEqual(inventory.count(self.db, "a"), 2)

    def test_instance_update_rolls_back_nodes_and_fixed_fields(self):
        with self.assertRaisesRegex(RuntimeError, "rollback"):
            with database.character.character_inventory_transaction(self.db, write=True) as transaction:
                updated = {**self.starter, "lv": 31, "extension": ["modified"]}
                transaction.synthesis_update_character("a", 7, 0, inventory.encode_character(updated))
                raise RuntimeError("rollback")
        self.assertEqual(inventory.stock(self.db, "a"), [self.starter])

    def test_draw_snapshot_is_independent_of_later_inventory_and_is_removed_with_owner(self):
        drawn = self.draw("a", 1, "saved")
        other_drawn = self.draw("b", 1, "saved")
        with database.character.character_inventory_transaction(self.db, write=True) as transaction:
            transaction.synthesis_delete_character("a", 7, 1)
            transaction.commit()
        self.assertEqual(self.draw("a", 1, "saved"), drawn)
        self.assertTrue(player_fixtures.delete_save(self.db, "a"))
        with database.core.connect(self.db) as db:
            columns = {row[0] for row in db.execute("SHOW COLUMNS FROM gacha_draws")}
            self.assertNotIn("result", columns)
            self.assertGreater(db.execute("SELECT count(*) FROM gacha_result_nodes").fetchone()[0], 0)
            self.assertEqual(db.execute(
                "SELECT count(*) FROM character_instance_nodes WHERE user_id = 'a'").fetchone()[0], 0)
        self.assertEqual(self.draw("b", 1, "saved"), other_drawn)
        self.assertEqual([row["serial_no"] for row in inventory.stock(self.db, "b")], [0, 1])

    def test_unidentified_draws_are_recorded_but_not_deduplicated(self):
        record = database.gacha.GachaTransaction.record_draw
        with patch.object(database.gacha.GachaTransaction, "record_draw", autospec=True, side_effect=record) as recorded:
            first = self.draw("a", 1)
            second = self.draw("a", 1)
        self.assertNotEqual(first, second)
        self.assertEqual([call.args[2] for call in recorded.call_args_list], [None, None])

    def test_friend_draw_without_definitions_does_not_grant(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = test_db(directory.name)
        fixtures.create_saves(path, [("a", 7)])
        fixtures.publish_rarities(path, self.catalog)
        inventory_fixtures.initialize_starter_inventory(path, "a", self.starter)
        fixtures.open_pool(path, "friend", [7, 9])
        player_fixtures.mark_tutorial_complete(path, "a")
        config = (b"cipher", b"signature", 63000)
        handler = SimpleNamespace(
            server=SimpleNamespace(db=path, original_config=config,
                                   character_catalog=None),
            path=service.FRIEND_GACHA_PATH, signed_protocol_available=lambda: True,
            require_starter_inventory=lambda *_: True, respond=Mock(), original_response=Mock())
        payload = {"user_id": "a", "session_id": "local", "device_id": "device",
                   "gacha_id": 1, "use_item": 0, "num": 1, "app_time": -1,
                   "local_request_id": "draw-1"}

        def request(data):
            plain = json.dumps(data, separators=(",", ":"))
            encrypted = base64.b64encode(wire_protocol.transform(plain.encode(), config[0])).decode()
            body = urlencode({"data": encrypted, "signature": wire_protocol.sign(plain, config[1])}).encode()
            handler.request_body = body
            handler.headers = Message()
            handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
            handler.headers["Content-Length"] = str(len(body))
            account_handler.AccountHandler.signed_protocol_post(handler)

        request(payload)
        self.assertEqual(handler.respond.call_args.args[0], 503)
        handler.original_response.assert_not_called()
        self.assertEqual(inventory.count(path, "a"), 1)

    def test_bad_arguments_missing_save_and_missing_starter_fail(self):
        for count in (0, 2, -1, 11, True, 1.0, "1", None, 2 ** 31):
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.draw("a", count)
        for user_id in (None, "", 1, "x" * 257):
            with self.subTest(user_id=user_id), self.assertRaises(ValueError):
                self.draw(user_id, 1)
        for request_id in ("", "bad id", "x" * 129, 1, True):
            with self.subTest(request_id=request_id), self.assertRaises(ValueError):
                self.draw("a", 1, request_id)
        with self.assertRaises(LookupError):
            self.draw("missing", 1)
        with self.assertRaises(LookupError):
            gacha.draw(self.db, "empty", 1, catalog={})
        self.assertEqual(inventory.count(self.db, "a"), 1)

    def test_serial_limit_capacity_and_gaps(self):
        high = copy.deepcopy(self.starter)
        high["serial_no"] = MAX_CLIENT_INT - 1
        inventory_fixtures.grant(self.db, "a", high)
        result = self.draw("a", 1)
        self.assertEqual(result[0]["serial_no"], MAX_CLIENT_INT)
        before = inventory.stock(self.db, "a")
        with self.assertRaises(OverflowError):
            self.draw("a", 1)
        self.assertEqual(inventory.stock(self.db, "a"), before)
        with patch.object(gacha, "MAX_INVENTORY", 2):
            with self.assertRaises(OverflowError):
                self.draw("b", 10)
            self.assertEqual(self.draw("b", 1)[0]["serial_no"], 1)
            with self.assertRaises(OverflowError):
                self.draw("b", 1)

    def test_ten_draw_serial_boundary_is_atomic(self):
        high = copy.deepcopy(self.starter)
        high["serial_no"] = MAX_CLIENT_INT - 10
        inventory_fixtures.grant(self.db, "a", high)
        result = self.draw("a", 10)
        self.assertEqual([x["serial_no"] for x in result],
                         list(range(MAX_CLIENT_INT - 9, MAX_CLIENT_INT + 1)))
        high["serial_no"] = MAX_CLIENT_INT - 9
        inventory_fixtures.grant(self.db, "b", high)
        before = inventory.stock(self.db, "b")
        with self.assertRaises(OverflowError):
            self.draw("b", 10)
        self.assertEqual(inventory.stock(self.db, "b"), before)

    def test_insert_failure_rolls_back_whole_batch(self):
        before = inventory.stock(self.db, "a")
        formation = inventory.equip_data(self.db, "a")
        add_character = database.gacha.GachaTransaction.add_character

        def fail_fifth(transaction, user_id, character_id, serial_no, data):
            if serial_no == 5:
                raise StorageConflict("rejected")
            return add_character(transaction, user_id, character_id, serial_no, data)

        with patch.object(database.gacha.GachaTransaction, "add_character", fail_fifth):
            with self.assertRaises(StorageConflict):
                self.draw("a", 10)
        self.assertEqual(inventory.stock(self.db, "a"), before)
        self.assertEqual(inventory.equip_data(self.db, "a"), formation)
        self.assertEqual(inventory.stock(self.db, "b"), [self.starter])

    def test_request_record_failure_rolls_back_inventory(self):
        with patch.object(database.gacha.GachaTransaction, "record_draw",
                          side_effect=StorageConflict("rejected")):
            with self.assertRaises(StorageConflict):
                self.draw("a", 10, "request-1")
        self.assertEqual(inventory.count(self.db, "a"), 1)

        with database.activities.transaction(self.db) as tx:
            self.assertEqual(tx.value("a", "friend"), 20000)

    def test_daily_free_single_and_friend_cost(self):
        with patch("game.server_clock.unix_seconds", return_value=86400):
            first = self.draw("a", 1, "once")
            self.assertEqual(self.draw("a", 1, "once"), first)
            self.draw("a", 1, "paid")
            self.draw("a", 10, "ten")
        with patch("game.server_clock.unix_seconds", return_value=172800):
            self.draw("a", 1, "next")
        with database.activities.transaction(self.db) as tx:
            self.assertEqual(tx.value("a", "friend"), 18900)
            self.assertEqual(tx.value("b", "friend"), 20000)

    def test_invalid_catalog_data_does_not_create_results(self):
        self.catalog[7]["param"]["em_id"] = 8
        with self.assertRaises(ValueError):
            self.draw("a", 10)
        self.assertEqual(inventory.count(self.db, "a"), 1)


if __name__ == "__main__":
    unittest.main()
