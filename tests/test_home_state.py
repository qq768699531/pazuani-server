import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from tests import home_fixtures, player_fixtures
from tests.mysql_instance import seed_db, test_db
from game import commander_state
import database
import database.commander
from game import home_state
from game import numeric_rules
from game import recovery
from . import fixtures


class HomeStateTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = test_db(self.directory.name)
        fixtures.create_saves(self.db, [("a", 41), ("b", 73)])
        self.commander = numeric_rules.load_commander_progression(seed_db())
        self.resources = numeric_rules.load_recovery_rules(seed_db())
        with database.commander.commander_transaction(self.db) as transaction:
            transaction.initialize_commander_experience("a", 100)
            transaction.create_wallet("a", 456, 12)

    def project(self, user_id="a", now=100):
        return home_fixtures.project(self.db, user_id, self.commander, self.resources, now=now)

    def test_reads_persisted_progress_and_wallet_without_granting_resources(self):
        with self.assertRaisesRegex(LookupError, "migration"):
            self.project()
        with database.commander.commander_transaction(self.db) as transaction:
            rules = commander_state.recovery_rules(2, self.resources)
            recovery.initialize_in_transaction(transaction, "a", rules, 10, 2, now=100)
        data = self.project()
        self.assertEqual({key: data["user_status"][key] for key in ("lv", "exp", "ryo", "anitama", "bp_max")}, {
            "lv": 2, "exp": 100, "ryo": 456, "anitama": 12, "bp_max": 3,
        })
        self.assertEqual(data["lv_status"]["pl_maxconsumption"], 20)
        self.assertEqual(data["lv_status"]["pl_beforexp"], 100)
        self.assertEqual(data["lv_status"]["pl_nextexp"], 221)
        self.assertEqual((data["user_status"]["stamina"], data["user_status"]["bp"]), (10, 2))
        with database.commander.commander_transaction(self.db) as transaction:
            self.assertEqual(transaction.read("a")[:4], (10, 100, 2, 100))
        with self.assertRaisesRegex(LookupError, "migration"):
            self.project("b")
        with database.commander.commander_transaction(self.db) as transaction:
            self.assertIsNone(transaction.commander_experience("b"))

    def test_existing_recovery_follows_persisted_commander_level(self):
        player_fixtures.mark_tutorial_complete(self.db, "a")
        rules = commander_state.recovery_rules(2, self.resources)
        home_fixtures.update_recovery(self.db, "a", rules, resource="stamina", amount=10, now=100)
        data = self.project(now=250)
        self.assertEqual((data["user_status"]["stamina"], data["user_status"]["stm_need_sec"]),
                         (10, 30))
        with database.commander.commander_transaction(self.db) as transaction:
            commander_state.award_in_transaction(
                transaction, "a", 121, self.commander, self.resources, now=250)
        data = self.project(now=300)
        self.assertEqual((data["user_status"]["lv"], data["lv_status"]["pl_maxconsumption"],
                          data["user_status"]["stamina"], data["user_status"]["bp_max"]),
                         (3, 20, 30, 3))
        self.assertEqual(data["lv_status"]["pl_maxfriend"], 50)
        self.assertEqual(data["rec_stm_h"], 20)

    def test_level_bonus_stops_at_six_and_does_not_bank_recovery_time(self):
        rules = commander_state.recovery_rules(2, self.resources)
        with database.commander.commander_transaction(self.db) as tx:
            recovery.initialize_in_transaction(tx, "a", rules, 10, 1, now=100)
            for amount, expected in ((121, 5), (0, 5), (500, 6)):
                commander_state.award_in_transaction(tx, "a", amount, self.commander,
                                                     self.resources, now=3700)
                self.assertEqual(tx.read("a")[2], expected)
        rules = commander_state.recovery_rules(self.project(now=7400)["user_status"]["lv"], self.resources)
        state = home_fixtures.update_recovery(self.db, "a", rules, resource="bp", amount=2, now=7500)
        self.assertEqual((state["bp"], state["bp_full"]), (4, 0))
        state = home_fixtures.update_recovery(self.db, "a", rules, resource="bp", amount=2, now=8000)
        self.assertEqual((state["bp"], state["bp_next"]), (2, 3600))
        self.assertEqual(self.project(now=11600)["user_status"]["bp"], 3)

    def test_missing_wallet_and_protocol_overflow_are_explicit(self):
        with database.commander.commander_transaction(self.db) as transaction:
            transaction.save_commander_experience("a", 2 ** 100)
        with self.assertRaises(OverflowError):
            self.project()
        with database.commander.commander_transaction(self.db) as transaction:
            self.assertEqual(transaction.commander_experience("a"), 2 ** 100)
            transaction.save_commander_experience("a", 100)
            player_fixtures.remove_wallet(transaction, "a")
        with self.assertRaisesRegex(LookupError, "wallet"):
            self.project()

    def test_incompatible_recovery_policy_is_not_silently_migrated(self):
        player_fixtures.mark_tutorial_complete(self.db, "a")
        old = commander_state.recovery_rules(4, self.resources)
        home_fixtures.update_recovery(self.db, "a", old, now=100)
        with self.assertRaises(recovery.RecoveryConflict):
            self.project(now=200)
        with database.commander.commander_transaction(self.db) as transaction:
            self.assertEqual(transaction.read("a")[4], old.stamina_max)

    def test_formal_bp_is_shared_by_tutorial_spending_retries_and_home(self):
        rules = commander_state.recovery_rules(2, self.resources)
        with database.commander.commander_transaction(self.db) as transaction:
            recovery.initialize_in_transaction(transaction, "a", rules, 10, 3, now=100)
        player_fixtures.set_tutorial_bp(self.db, "a", 0, 1)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: home_state.consume_tutorial_bp(
                self.db, "a", self.commander, self.resources, now=100), range(6)))
        self.assertEqual(results, [{"m_bp_rec_all": 3600}] * 6)
        self.assertEqual(self.project()["user_status"]["bp"], 2)
        self.assertEqual(home_state.record_tutorial_boss_result(self.db, "a", 10, 1.0), 2)
        self.assertEqual(home_state.record_tutorial_boss_result(self.db, "a", 10, 1.0), 2)
        self.assertIsNone(home_state.record_tutorial_boss_result(self.db, "a", 11, 1.0))
        self.assertTrue(player_fixtures.mark_tutorial_complete(self.db, "a"))
        self.assertEqual(self.project()["user_status"]["bp"], 2)
        self.assertEqual(self.project(now=3700)["user_status"]["bp"], 3)

    def test_tutorial_resource_receipt_failure_rolls_back_spend(self):
        rules = commander_state.recovery_rules(2, self.resources)
        with database.commander.commander_transaction(self.db) as transaction:
            recovery.initialize_in_transaction(transaction, "a", rules, 10, 3, now=100)
        with mock.patch.object(database.commander.CommanderTransaction, "record_tutorial_resource_use",
                               side_effect=RuntimeError("receipt failed")):
            with self.assertRaises(RuntimeError):
                home_state.consume_tutorial_bp(self.db, "a", self.commander, self.resources, now=100)
        self.assertEqual(self.project()["user_status"]["bp"], 3)
        with database.commander.commander_transaction(self.db) as transaction:
            self.assertIsNone(transaction.tutorial_resource_use("a"))

    def test_explicit_legacy_snapshot_is_atomic_and_retry_does_not_refill(self):
        snapshot = {
            "experience": 0, "money": 25, "anitama": 2, "stamina": 20, "bp": 1,
            "stamina_anchor": 100, "bp_anchor": 100, "display_name": "Saved player",
            "settings": dict(numeric_rules.load_home_menu(seed_db())["initial_settings"]),
        }
        with mock.patch.object(player_fixtures, "record_home_migration",
                               side_effect=RuntimeError("migration interrupted")):
            with self.assertRaises(RuntimeError):
                home_fixtures.migrate_legacy(self.db, "b", snapshot, self.commander, self.resources, now=150)
        with database.commander.commander_transaction(self.db) as transaction:
            self.assertIsNone(transaction.commander_experience("b"))
            self.assertIsNone(transaction.wallet_balance("b"))
            self.assertIsNone(transaction.read("b"))
            self.assertIsNone(transaction.home_settings("b"))
        home_fixtures.migrate_legacy(self.db, "b", snapshot, self.commander, self.resources, now=150)
        data = self.project("b", now=150)["user_status"]
        self.assertEqual((data["stamina"], data["bp"], data["ryo"], data["anitama"]), (20, 1, 25, 2))
        rules = commander_state.recovery_rules(1, self.resources)
        home_fixtures.update_recovery(self.db, "b", rules, resource="bp", amount=1, now=150)
        home_fixtures.migrate_legacy(self.db, "b", snapshot, self.commander, self.resources, now=150)
        self.assertEqual(self.project("b", now=150)["user_status"]["bp"], 0)
        with self.assertRaises(recovery.RecoveryConflict):
            home_fixtures.migrate_legacy(
                self.db, "b", {**snapshot, "bp": 3}, self.commander, self.resources, now=150)
        with self.assertRaises(recovery.RecoveryConflict):
            home_fixtures.migrate_legacy(self.db, "a", snapshot, self.commander, self.resources, now=150)
        self.assertEqual(self.project("b", now=150)["user_status"]["bp"], 0)
        self.assertTrue(player_fixtures.delete_save(self.db, "b"))
        with database.commander.commander_transaction(self.db) as transaction:
            self.assertIsNone(transaction.home_settings("b"))
            self.assertIsNone(player_fixtures.home_migration(transaction, "b"))
