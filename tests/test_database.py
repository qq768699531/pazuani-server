from game import tutorial as tutorial_rules
import tempfile
import unittest

from tests import mail_fixtures, player_fixtures
from database import core
from database.activities import Activities
from database.inventory import InventoryTransaction
from database.restaurant import RestaurantTransaction
import database
import database.player
from database.core import StorageConflict, connect
from tests.mysql_instance import test_db
from game import missions, preferences
from game import wallet
from . import fixtures


class DatabaseTest(unittest.TestCase):
    def test_pending_friend_requests_count_only_incoming_and_follow_save_lifetime(self):
        with tempfile.TemporaryDirectory() as directory:
            db = test_db(directory)
            fixtures.create_saves(db, [("a", 1), ("b", 1), ("c", 1)])
            add = player_fixtures.add_pending_friend_request
            count = database.player.incoming_friend_request_count
            self.assertFalse(add(db, "a", "a"))
            self.assertFalse(add(db, "missing", "a"))
            self.assertTrue(add(db, "b", "a"))
            self.assertFalse(add(db, "b", "a"))
            self.assertTrue(add(db, "c", "a"))
            self.assertTrue(add(db, "a", "b"))
            self.assertTrue(add(db, "c", "b"))
            self.assertEqual([count(db, user) for user in "abc"], [2, 2, 0])
            player_fixtures.delete_save(db, "a")
            self.assertIsNone(count(db, "a"))
            player_fixtures.create_save(db, "a", 1)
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

    def test_battle_report_is_idempotent_and_belongs_to_the_save(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            fixtures.create_saves(path, [("one", 1), ("two", 2)])
            with core.transaction(path, Activities) as tx:
                tx.store("one", "battle.mission", {"ordinary": False})
            report = {key: index for index, (key, _, _) in enumerate(missions.GOALS)}
            report["defeat_enemy_array"] = [-(2 ** 31), 0, 2 ** 31 - 1]
            self.assertFalse(missions.report(path, "one", report))
            player_fixtures.mark_tutorial_complete(path, "one")
            player_fixtures.mark_tutorial_complete(path, "two")
            self.assertTrue(missions.report(path, "one", report))
            self.assertTrue(missions.report(path, "one", report))
            self.assertFalse(missions.report(path, "one", dict(report, defeat_enemy_array=[])))
            self.assertFalse(missions.report(path, "two", report))
            self.assertTrue(player_fixtures.delete_save(path, "one"))
            player_fixtures.create_save(path, "one", 1)
            player_fixtures.mark_tutorial_complete(path, "one")
            self.assertFalse(missions.report(path, "one", report))
            self.assertNotIn("settings", database.tables.PlayerHomeSettings.columns())

    def test_tutorial_state_persists(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            player_fixtures.create_save(path, "1", 42)
            self.assertEqual(player_fixtures.tutorial_progress(path, "1"), 0)
            self.assertTrue(tutorial_rules.update_tutorial_progress(path, "1", 3))
            self.assertFalse(tutorial_rules.update_tutorial_progress(path, "1", 2))
            self.assertEqual(player_fixtures.tutorial_progress(path, "1"), 3)
            self.assertTrue(tutorial_rules.update_tutorial_topics(path, "1", 1))
            self.assertTrue(tutorial_rules.update_tutorial_topics(path, "1", 4))
            self.assertEqual(player_fixtures.tutorial_topics(path, "1"), 5)
            self.assertTrue(tutorial_rules.update_tutorial_progress(path, "1", 9))
            self.assertTrue(database.player.is_tutorial_complete(path, "1"))
            self.assertFalse(database.player.tutorial_pending(path, "1"))
            self.assertEqual(player_fixtures.tutorial_progress(path, "1"), 9)
            self.assertTrue(player_fixtures.mark_tutorial_complete(path, "1"))
            self.assertFalse(tutorial_rules.update_tutorial_progress(path, "1", 8))
            self.assertFalse(tutorial_rules.update_tutorial_progress(path, "missing", 9))
            self.assertFalse(tutorial_rules.update_tutorial_topics(path, "missing", 1))

    def test_missing_save_is_rejected_and_uncommitted_writes_roll_back(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            with self.assertRaises(StorageConflict):
                preferences.set_picture(path, "missing", 1)
            player_fixtures.create_save(path, "1", 42)
            with self.assertRaises(RuntimeError):
                with core.transaction(path, InventoryTransaction) as transaction:
                    transaction.create_wallet("1", 7, 9)
                    raise RuntimeError("interrupt transaction")
            with core.transaction(path, InventoryTransaction, write=False) as transaction:
                self.assertIsNone(transaction.wallet_balance("1"))

    def test_save_identifiers_are_bound_as_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            special_user = "player' OR 1=1 --"
            fixtures.create_saves(path, [(special_user, 1), ("other", 2)])
            player_fixtures.put_item(path, special_user, 4, 3, 0, "", "", 0, 0)
            self.assertEqual(len(database.player.items(path, special_user)), 1)
            self.assertEqual(database.player.items(path, "other"), [])
            self.assertTrue(player_fixtures.delete_save(path, special_user))
            self.assertTrue(database.player.save_exists(path, "other"))

    def test_schema_has_no_foreign_keys_and_delete_cleans_player_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            fixtures.create_saves(path, [("a", 1), ("b", 2)])
            from database.tables import MODELS
            self.assertFalse(any(model.__table__.foreign_keys for model in MODELS.values()))
            fixtures.insert_wallet(path, "a", 8, 2)
            fixtures.insert_wallet(path, "b", 3, 1)
            preferences.set_picture(path, "a", 1)
            mail_fixtures.deliver(path, "a", "m", "subject", "body", "date", False, money=1)
            player_fixtures.put_item(path, "a", 5, 2, 0, "", "", 0, 0)
            with core.transaction(path, RestaurantTransaction) as tx:
                tx.record_restaurant_home("a", "2026-12-13 00:00:00", 0)
                tx.put("a", "meal.decay_through", 20000)
            self.assertTrue(player_fixtures.delete_save(path, "a"))
            self.assertFalse(player_fixtures.delete_save(path, "a"))
            self.assertIsNone(wallet.balance(path, "a"))
            self.assertIsNone(mail_fixtures.count(path, "a"))
            self.assertIsNone(preferences.get(path, "a"))
            self.assertEqual(wallet.balance(path, "b"), {"money": 3, "anitama": 1})
            player_fixtures.create_save(path, "a", 1)
            self.assertEqual(wallet.balance(path, "a"), {"money": 0, "anitama": 0})
            self.assertEqual(mail_fixtures.count(path, "a"), {"notOpenNum": 0})
            self.assertEqual(database.player.items(path, "a"), [])
            with core.transaction(path, RestaurantTransaction, write=False) as tx:
                self.assertIsNone(tx.state("a"))
                self.assertIsNone(tx.value("a", "meal.decay_through", None))
