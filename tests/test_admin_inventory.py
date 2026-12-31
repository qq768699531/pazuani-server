from game import tutorial as tutorial_rules
import copy
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from tests import inventory_fixtures, player_fixtures
from tests.fixtures import trace_sql
from database import core
from database.character import CharacterInventoryTransaction
from database.core import StorageConflict
from tests.mysql_instance import seed_db, test_db
from game import character_definitions
from game import character_inventory
import database
import game.player
from game import wallet
from game import numeric_rules
from game.domain.numeric_rules import character_cumulative_experience_for_level
from game import inventory_edits as admin


class ExistingPlayerDomainTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = test_db(directory.name)
        self.catalog = character_definitions.load(self.path)
        for user, character in (("one", 1), ("two", 3)):
            player_fixtures.create_save(self.path, user, character)
            inventory_fixtures.initialize_starter_inventory(
                self.path, user, character_definitions.stock_character(self.catalog, character, db=seed_db()))
        second = character_definitions.stock_character(self.catalog, 2, db=seed_db())
        second["opaque_state"] = {"keep": [1, 2, 3]}
        inventory_fixtures.grant(self.path, "one", second)

    def records(self, user="one"):
        return admin.instances(self.path, user)["instances"]

    def change(self, row, **values):
        return {"char_id": row["char_id"], "serial_no": row["serial_no"],
                "expected": row["revision"], "changes": values}

    def test_admin_inventory_reads_are_bounded_and_storage_is_not_selectable(self):
        from contextlib import contextmanager
        connect = database.core.connect
        statements = []

        @contextmanager
        def traced(path):
            with connect(path) as db:
                with trace_sql(db, statements):
                    yield db

        def read(operation, limit, *args):
            statements.clear()
            with mock.patch.object(database.core, "connect", traced):
                result = operation(self.path, "one", *args)
            self.assertEqual(sum(s.lstrip().upper().startswith("SELECT") for s in statements), limit)
            return result

        before = read(admin.instances, 3)["instances"]
        read(admin.formation, 5)
        for serial in range(1, 50):
            inventory_fixtures.grant(self.path, "one", character_definitions.stock_character(self.catalog, 2, serial, db=seed_db()))
        with core.transaction(self.path, CharacterInventoryTransaction) as tx:
            tx.move_character("one", 2, 0, store=True)
        page = read(admin.instances, 3)
        self.assertEqual(page["total"], 51)
        self.assertEqual(len(page["instances"]), 50)
        self.assertEqual(page["instances"][:2], before)
        self.assertEqual([row["serial_no"] for row in read(admin.instances, 3, 2)["instances"]], [49])
        choices = read(admin.formation, 5)["choices"]
        self.assertEqual(len(choices), 50)
        self.assertNotIn((2, 0), [(row["id"], row["sn"]) for row in choices])
        self.assertEqual(choices[-1]["name"], before[1]["name"])

    def test_stored_character_still_protects_star(self):
        from game import definition_edits as admin_definitions
        with core.transaction(self.path, CharacterInventoryTransaction) as tx:
            tx.move_character("one", 2, 0, store=True)
        star = self.catalog[2]["star_id"]
        with self.assertRaisesRegex(ValueError, "仍由 1 名玩家持有"):
            admin_definitions.update_characters(self.path, [dict(id=2, star_id=7 if star != 7 else 2)])

    def test_legacy_zero_uids_are_distinct_and_stable(self):
        with database.core.connect(self.path) as db:
            db.execute("UPDATE character_instance_nodes SET value='0' WHERE field='uid'")
            db.commit()
        records = self.records()
        self.assertEqual(len({r["uid"] for r in records}), 2)
        stock = character_inventory.stock(self.path, "one", self.catalog)
        self.assertEqual([r["uid"] for r in records], [str(u["uid"]) for u in stock])
        leader = character_inventory.equip_data(self.path, "one", self.catalog)["equipData"]["tbl_list"][0]["charaList"][0]
        self.assertEqual(leader["uid"], stock[0]["uid"])
        self.assertGreater(leader["uid"], 0)

    def test_growth_edit_reaches_stock_and_formation_without_touching_definitions_or_other_user(self):
        before = character_inventory.stock(self.path, "one", self.catalog)
        other = character_inventory.stock(self.path, "two", self.catalog)
        previous_wallet = wallet.balance(self.path, "one")
        record = self.records()[0]
        result = admin.update_instances(self.path, "one", [self.change(record, lv=5)])["instances"][0]
        expected_xp = character_cumulative_experience_for_level(
            5, numeric_rules.load_character_progression(seed_db()), record["max_level"])
        self.assertEqual(result["values"]["exp"], expected_xp)
        stored = character_inventory.stock(self.path, "one", self.catalog)
        expected = copy.deepcopy(before)
        expected[0].update(lv=5, exp=expected_xp)
        self.assertEqual(stored, expected)
        formation = character_inventory.equip_data(self.path, "one", self.catalog)
        self.assertEqual(formation["equipData"]["tbl_list"][0]["charaList"][0]["lv"], 5)
        result = admin.update_instances(self.path, "one", [self.change(result, exp=0)])["instances"][0]
        self.assertEqual(result["values"]["lv"], 1)
        self.path.mysql.verify()
        self.assertEqual(self.records()[0], result)
        self.assertEqual(character_definitions.load(self.path), self.catalog)
        self.assertEqual(character_inventory.stock(self.path, "two", self.catalog), other)
        self.assertEqual(wallet.balance(self.path, "one"), previous_wallet)

    def test_high_rarity_edits_use_the_same_level_and_total_experience_boundaries(self):
        record = self.records("two")[0]
        self.assertEqual(record["char_id"], 3)
        for edits, level, total in ((dict(lv=2), 2, 201), (dict(exp=200), 1, 200),
                                    (dict(lv=30), 30, 20802), (dict(exp=22022), 31, 22022)):
            record = admin.update_instances(self.path, "two", [self.change(record, **edits)])["instances"][0]
            self.assertEqual((record["values"]["lv"], record["values"]["exp"]), (level, total))

    def test_batch_is_atomic_strict_and_user_scoped(self):
        records = self.records()
        for invalid in (
                self.change(records[1], lv=records[1]["max_level"] + 1),
                self.change(records[1], lv=5, exp=0),
                self.change(records[1], favorites=True),
                {**self.change(records[1], lv=2), "expected": "stale"},
                {**self.change(records[1], lv=2), "serial_no": 99},
                self.change(records[1], reinforcement_rank=1)):
            with self.subTest(invalid=invalid), self.assertRaises((ValueError, LookupError)):
                admin.update_instances(self.path, "one", [self.change(records[0], lv=2), invalid])
            self.assertEqual(self.records(), records)
        foreign = self.records("two")[0]
        with self.assertRaises(LookupError):
            admin.update_instances(self.path, "one", [self.change(foreign, lv=2)])
        with mock.patch.object(character_inventory, "encode_character", wraps=character_inventory.encode_character):
            result = admin.update_instances(self.path, "one", [self.change(row, lv=3) for row in records])
        self.assertEqual([row["values"]["lv"] for row in result["instances"]], [3, 3])
        with core.transaction(self.path, CharacterInventoryTransaction, write=False) as transaction:
            data = [row[0] for row in transaction.character_stock("one")]
        self.assertEqual(data[1]["opaque_state"], {"keep": [1, 2, 3]})

    def test_two_pages_cannot_overwrite_the_same_instance_revision(self):
        record = self.records()[0]
        def update(level):
            try:
                admin.update_instances(self.path, "one", [self.change(record, lv=level)])
                return "saved"
            except ValueError:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as executor:
            result = list(executor.map(update, (5, 6)))
        self.assertEqual(sorted(result), ["conflict", "saved"])

    def test_formation_roundtrip_five_slots_ownership_and_failed_batch_rollback(self):
        inventory_fixtures.save_formation(self.path, "one", 0, [{"tblId": 2, "slotList": [None] * 5}])
        previous = admin.formation(self.path, "one")
        slots = [None, None, None, None, {"id": 2, "sn": 0}]
        result = admin.update_formation(self.path, "one", {
            "tables": [{"tblId": 2, "slotList": slots}], "equip_tbl_id": 2}, previous["revision"])
        self.path.mysql.verify()
        self.assertEqual(admin.formation(self.path, "one")["values"], result["values"])
        self.assertEqual(inventory_fixtures.home_party(self.path, "one", self.catalog)[4]["iImageNo"], 2)
        self.assertEqual(character_inventory.equip_data(self.path, "one")["equipData"]["equip_tbl_id"], 2)
        invalid_slots = ([], [None] * 5, [{"id": 3, "sn": 0}] + [None] * 4,
                         [{"id": 2, "sn": 0}] * 2 + [None] * 3)
        for invalid in invalid_slots:
            with self.subTest(invalid=invalid), self.assertRaises((ValueError, LookupError)):
                admin.update_formation(self.path, "one", {
                    "tables": [{"tblId": 2, "slotList": invalid}]}, result["revision"])
            self.assertEqual(admin.formation(self.path, "one")["values"], result["values"])
        with self.assertRaisesRegex(ValueError, "changed since"):
            admin.update_formation(self.path, "one", {"equip_tbl_id": 0}, previous["revision"])
        with mock.patch.object(CharacterInventoryTransaction, "select_formation",
                               side_effect=StorageConflict("injected")):
            with self.assertRaises(StorageConflict):
                admin.update_formation(self.path, "one", {"equip_tbl_id": 0,
                    "tables": [{"tblId": 0, "slotList": slots}]}, result["revision"])
        self.assertEqual(admin.formation(self.path, "one")["values"], result["values"])
        self.assertEqual(admin.formation(self.path, "two")["values"]["equip_tbl_id"], 0)

    def test_tutorial_is_monotonic_confirmed_atomic_and_never_replays_rewards(self):
        before = tutorial_rules.editable_state(self.path, "one")
        game.player.record_story_played(self.path, "one", 10, 20)
        events = game.player.played_story_events(self.path, "one")
        state = tutorial_rules.update_tutorial(self.path, "one", {"progress": 5, "topics": 3}, before["revision"])
        self.assertEqual(player_fixtures.tutorial_progress(self.path, "one"), 5)
        self.assertEqual(player_fixtures.tutorial_topics(self.path, "one"), 3)
        for changes, confirmed in (({"progress": 4}, False), ({"topics": 1}, False),
                                   ({"progress": 9, "topics": 7}, False)):
            with self.assertRaises(ValueError):
                tutorial_rules.update_tutorial(self.path, "one", changes, state["revision"], confirmed)
            self.assertEqual(tutorial_rules.editable_state(self.path, "one"), state)
        state = tutorial_rules.update_tutorial(self.path, "one", {"progress": 9}, state["revision"], True)
        self.assertTrue(game.player.is_tutorial_complete(self.path, "one"))
        with self.assertRaises(ValueError):
            tutorial_rules.update_tutorial(self.path, "one", {"progress": 0}, state["revision"])
        self.path.mysql.verify()
        self.assertEqual(tutorial_rules.editable_state(self.path, "one"), state)
        self.assertEqual(game.player.played_story_events(self.path, "one"), events)
        self.assertEqual(tutorial_rules.editable_state(self.path, "two"), before)
        self.assertTrue(tutorial_rules.update_tutorial_progress(self.path, "one", 9))
        self.assertFalse(tutorial_rules.update_tutorial_progress(self.path, "one", 8))
        self.assertTrue(tutorial_rules.update_tutorial_topics(self.path, "one", 4))
        with self.assertRaisesRegex(ValueError, "changed since"):
            tutorial_rules.update_tutorial(self.path, "one", {"topics": 7}, state["revision"])


if __name__ == "__main__":
    unittest.main()
