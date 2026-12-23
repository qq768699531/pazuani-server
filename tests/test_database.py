import tempfile
import unittest
from pathlib import Path

import database
import database.core
import database.inventory
import database.player
from database.core import StorageError
from database.core import StorageConflict, connect
from tests.mysql_instance import test_db
from game import character_inventory
from game import evolution_inventory
from game import gacha
from game import mail
from game import preferences
from game import recovery
from game import restaurant
from game import story_gifts
from game import wallet
from . import fixtures


class DatabaseTest(unittest.TestCase):
    def test_pending_friend_requests_count_only_incoming_and_follow_save_lifetime(self):
        with tempfile.TemporaryDirectory() as directory:
            db = test_db(directory)
            fixtures.create_saves(db, [("a", 1), ("b", 1), ("c", 1)])
            add = database.player.add_pending_friend_request
            count = database.player.incoming_friend_request_count
            self.assertFalse(add(db, "a", "a"))
            self.assertFalse(add(db, "missing", "a"))
            self.assertTrue(add(db, "b", "a"))
            self.assertFalse(add(db, "b", "a"))
            self.assertTrue(add(db, "c", "a"))
            self.assertTrue(add(db, "a", "b"))
            self.assertTrue(add(db, "c", "b"))
            database.player.initialize_saves(db)
            self.assertEqual([count(db, user) for user in "abc"], [2, 2, 0])
            database.player.delete_save(db, "a")
            self.assertIsNone(count(db, "a"))
            database.player.create_save(db, "a", 1)
            self.assertEqual([count(db, user) for user in "abc"], [0, 1, 0])

    def test_unexpected_schema_is_rejected_without_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            with connect(path) as db:
                db.execute("CREATE TABLE preserved (value TEXT)")
                try:
                    db.execute("INSERT INTO preserved VALUES ('keep')")
                    db.commit()
                    with self.assertRaisesRegex(ValueError, "incomplete MySQL"):
                        path.mysql.verify()
                    self.assertEqual(db.execute("SELECT value FROM preserved").fetchone()[0], "keep")
                finally:
                    db.execute("DROP TABLE preserved")

    def test_tutorial_mission_fields_are_relational_and_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            fixtures.create_saves(path, [("one", 1), ("two", 2)])
            for user in ("one", "two"):
                database.player.set_tutorial_bp(path, user, 0, 1)
                self.assertEqual(database.player.record_tutorial_boss_result(path, user, 8, 1.0), 0)
            mission = {key: index for index, key in enumerate(database.player._MISSION_COUNTERS)}
            mission["defeat_enemy_array"] = [-(2 ** 31), 0, 2 ** 31 - 1]
            with self.assertRaises(StorageError):
                database.player.record_tutorial_mission_battle(
                    path, "two", {**mission, "defeat_enemy_array": [1, 2 ** 64]})
            self.assertIsNone(database.player.mission_battle_parameters(path, "two"))
            self.assertTrue(database.player.record_tutorial_mission_battle(path, "one", mission))
            self.assertTrue(database.player.record_tutorial_mission_battle(path, "one", mission))
            self.assertFalse(database.player.record_tutorial_mission_battle(
                path, "one", {**mission, "defeat_enemy_array": list(reversed(mission["defeat_enemy_array"]))}))
            self.assertEqual(database.player.mission_battle_parameters(path, "one"), mission)
            self.assertIsNone(database.player.mission_battle_parameters(path, "two"))
            self.assertTrue(database.player.delete_save(path, "one"))
            with database.core.connect(path) as connection:
                self.assertEqual(connection.execute(
                    "SELECT count(*) FROM tutorial_mission_enemies WHERE user_id = ?", ("one",)
                ).fetchone()[0], 0)
                self.assertNotIn("parameters", {row[0] for row in connection.execute(
                    "SHOW COLUMNS FROM tutorial_mission_battles")})
                self.assertNotIn("settings", {row[0] for row in connection.execute(
                    "SHOW COLUMNS FROM player_home_settings")})

    def test_tutorial_state_persists(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            database.player.initialize_saves(path)
            database.player.create_save(path, "1", 42)
            database.player.initialize_saves(path)
            self.assertEqual(database.player.tutorial_progress(path, "1"), 0)
            self.assertTrue(database.player.update_tutorial_progress(path, "1", 3))
            self.assertFalse(database.player.update_tutorial_progress(path, "1", 2))
            self.assertEqual(database.player.tutorial_progress(path, "1"), 3)
            self.assertTrue(database.player.update_tutorial_topics(path, "1", 1))
            self.assertTrue(database.player.update_tutorial_topics(path, "1", 4))
            self.assertEqual(database.player.tutorial_topics(path, "1"), 5)
            self.assertTrue(database.player.update_tutorial_progress(path, "1", 9))
            self.assertTrue(database.player.is_tutorial_complete(path, "1"))
            self.assertFalse(database.player.tutorial_pending(path, "1"))
            self.assertEqual(database.player.tutorial_progress(path, "1"), 9)
            self.assertTrue(database.player.mark_tutorial_complete(path, "1"))
            self.assertFalse(database.player.update_tutorial_progress(path, "1", 8))
            self.assertFalse(database.player.update_tutorial_progress(path, "missing", 9))
            self.assertFalse(database.player.update_tutorial_topics(path, "missing", 1))

    def test_missing_save_is_rejected_and_uncommitted_writes_roll_back(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            database.player.initialize_saves(path)
            preferences.initialize(path)
            wallet.initialize(path)
            with self.assertRaises(StorageConflict):
                preferences.set_picture(path, "missing", 1)
            database.player.create_save(path, "1", 42)
            with self.assertRaises(RuntimeError):
                with database.inventory.inventory_transaction(path, write=True) as transaction:
                    transaction.create_wallet("1", 7, 9)
                    raise RuntimeError("interrupt transaction")
            with database.inventory.inventory_transaction(path) as transaction:
                self.assertIsNone(transaction.wallet_balance("1"))

    def test_save_identifiers_are_bound_as_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            special_user = "player' OR 1=1 --"
            fixtures.create_saves(path, [(special_user, 1), ("other", 2)])
            database.player.put_item(path, special_user, 4, 3, 0, "", "", 0, 0)
            self.assertEqual(len(database.player.items(path, special_user)), 1)
            self.assertEqual(database.player.items(path, "other"), [])
            self.assertTrue(database.player.delete_save(path, special_user))
            self.assertTrue(database.player.save_exists(path, "other"))

    def test_schema_has_no_foreign_keys_and_delete_cleans_player_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            fixtures.create_saves(path, [("a", 1), ("b", 2)])
            for module in (character_inventory, evolution_inventory, gacha, mail, preferences,
                           recovery, restaurant, story_gifts, wallet):
                module.initialize(path)
            schema = Path(database.core.__file__).with_name("statements.sql").read_text(encoding="utf-8")
            self.assertNotRegex(schema, r"(?i)\b(?:references\s+\w+|foreign\s+key)\b")
            fixtures.insert_wallet(path, "a", 8, 2)
            fixtures.insert_wallet(path, "b", 3, 1)
            preferences.set_picture(path, "a", 1)
            mail.deliver(path, "a", "m", "subject", "body", "date", False, money=1)
            database.player.put_item(path, "a", 5, 2, 0, "", "", 0, 0)
            with database.restaurant.restaurant_transaction(path, write=True) as tx:
                tx.record_restaurant_home("a", "2026-12-13 00:00:00", 0)
                tx.put("a", "meal.decay_through", 20000)
            self.assertTrue(database.player.delete_save(path, "a"))
            self.assertFalse(database.player.delete_save(path, "a"))
            self.assertIsNone(wallet.balance(path, "a"))
            self.assertIsNone(mail.count(path, "a"))
            self.assertIsNone(preferences.get(path, "a"))
            self.assertEqual(wallet.balance(path, "b"), {"money": 3, "anitama": 1})
            database.player.create_save(path, "a", 1)
            self.assertEqual(wallet.balance(path, "a"), {"money": 0, "anitama": 0})
            self.assertEqual(mail.count(path, "a"), {"notOpenNum": 0})
            self.assertEqual(database.player.items(path, "a"), [])
            with database.restaurant.restaurant_transaction(path) as tx:
                self.assertIsNone(tx.state("a"))
                self.assertIsNone(tx.value("a", "meal.decay_through", None))
