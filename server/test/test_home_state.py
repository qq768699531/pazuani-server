import os
import tempfile
import unittest

import commander_state
import database
import home_state
import numeric_rules
import recovery
from . import fixtures


class HomeStateTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = os.path.join(self.directory.name, "home.sqlite")
        fixtures.create_saves(self.db, [("a", 41), ("b", 73)])
        recovery.initialize(self.db)
        self.commander = numeric_rules.load_commander_progression()
        self.resources = numeric_rules.load_recovery_rules()
        with database.commander_transaction(self.db) as transaction:
            transaction.initialize_commander_experience("a", 100)
            transaction.create_wallet("a", 456, 12)

    def project(self, user_id="a", now=100):
        return home_state.project(self.db, user_id, self.commander, self.resources, now=now)

    def test_reads_persisted_progress_and_wallet_without_granting_resources(self):
        data = self.project()
        self.assertEqual(data["user_status"], {
            "lv": 2, "exp": 100, "ryo": 456, "anitama": 12, "bp_max": 3,
        })
        self.assertEqual(data["lv_status"]["pl_maxconsumption"], 101)
        self.assertEqual(data["lv_status"]["pl_beforexp"], 100)
        self.assertEqual(data["lv_status"]["pl_nextexp"], 221)
        self.assertNotIn("stamina", data["user_status"])
        self.assertNotIn("bp", data["user_status"])
        with database.commander_transaction(self.db) as transaction:
            self.assertIsNone(transaction.read("a"))
        self.assertIsNone(self.project("b"))
        with database.commander_transaction(self.db) as transaction:
            self.assertIsNone(transaction.commander_experience("b"))

    def test_existing_recovery_follows_persisted_commander_level(self):
        database.mark_tutorial_complete(self.db, "a")
        rules = commander_state.recovery_rules(2, self.resources)
        recovery.update(self.db, "a", rules, resource="stamina", amount=10, now=100)
        data = self.project(now=250)
        self.assertEqual((data["user_status"]["stamina"], data["user_status"]["stm_need_sec"]),
                         (91, 150))
        with database.commander_transaction(self.db) as transaction:
            commander_state.award_in_transaction(
                transaction, "a", 121, self.commander, self.resources, now=250)
        data = self.project(now=300)
        self.assertEqual((data["user_status"]["lv"], data["lv_status"]["pl_maxconsumption"],
                          data["user_status"]["stamina"], data["user_status"]["bp_max"]),
                         (3, 102, 91, 3))

    def test_missing_wallet_and_protocol_overflow_are_explicit(self):
        with database.commander_transaction(self.db) as transaction:
            transaction.save_commander_experience("a", 2 ** 100)
        with self.assertRaises(OverflowError):
            self.project()
        with database.commander_transaction(self.db) as transaction:
            self.assertEqual(transaction.commander_experience("a"), 2 ** 100)
            transaction.save_commander_experience("a", 100)
            transaction.remove_wallet("a")
        with self.assertRaisesRegex(LookupError, "wallet"):
            self.project()

    def test_incompatible_recovery_policy_is_not_silently_migrated(self):
        database.mark_tutorial_complete(self.db, "a")
        old = commander_state.recovery_rules(1, self.resources)
        recovery.update(self.db, "a", old, now=100)
        with self.assertRaises(recovery.RecoveryConflict):
            self.project(now=200)
        with database.commander_transaction(self.db) as transaction:
            self.assertEqual(transaction.read("a")[4], old.stamina_max)
