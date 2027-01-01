import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from tests import home_fixtures, player_fixtures
from tests.mysql_instance import seed_db, test_db
from game import commander_state
from database import core
from database.commander import CommanderTransaction
from game import tutorial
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
        with core.transaction(self.db, CommanderTransaction) as transaction:
            transaction.initialize_commander_experience("a", 100)
            transaction.create_wallet("a", 456, 12)

    def project(self, user_id="a", now=100):
        return home_fixtures.project(self.db, user_id, self.commander, self.resources, now=now)

    def test_reads_persisted_progress_and_wallet_without_granting_resources(self):
        with self.assertRaisesRegex(LookupError, "recovery_state_unavailable"):
            self.project()
        with core.transaction(self.db, CommanderTransaction) as transaction:
            rules = commander_state.recovery_rules(2, self.resources)
            recovery.initialize_in_transaction(transaction, "a", rules, 10, 2, now=100)
        data = self.project()
        self.assertEqual({key: data["user_status"][key] for key in ("lv", "exp", "ryo", "anitama", "bp_max")}, {
            "lv": 2, "exp": 100, "ryo": 456, "anitama": 12, "bp_max": 3,
        })
        self.assertEqual(data["lv_status"]["pl_maxconsumption"], 15)
        self.assertEqual(data["lv_status"]["pl_beforexp"], 99)
        self.assertEqual(data["lv_status"]["pl_nextexp"], 220)
        self.assertEqual((data["user_status"]["stamina"], data["user_status"]["bp"]), (10, 2))
        with core.transaction(self.db, CommanderTransaction) as transaction:
            self.assertEqual(transaction.read("a")[:4], (10, 100, 2, 100))
        with self.assertRaisesRegex(LookupError, "commander_progress_missing"):
            self.project("b")
        with core.transaction(self.db, CommanderTransaction) as transaction:
            self.assertIsNone(transaction.commander_experience("b"))

    def test_original_high_level_stamina_and_remaining_xp_survive_home_reads(self):
        # docs/VIDEO_923.md 原图。只复现已有余额，不推断获得途径或原版累计经验。
        for user, level, current, cap, remaining, xp in (("a", 904, 290, 290, 1274485, 1687229709),
                                                         ("b", 920, 523, 294, 1653696, 1774964130)):
            with self.subTest(level=level):
                rules = commander_state.recovery_rules(level, self.resources)
                with core.transaction(self.db, CommanderTransaction) as tx:
                    if user == "b":
                        tx.initialize_commander_experience(user, xp)
                        tx.create_wallet(user, 456, 12)
                    else:
                        tx.save_commander_experience(user, xp)
                    tx.save(user, current, 100, 3, 100, rules.policy)
                for now in (100, 3700):
                    data = self.project(user, now=now)
                    self.assertEqual(data["lv_status"]["pl_nextexp"] - data["user_status"]["exp"] + 1,
                                     remaining)
                    self.assertEqual((data["user_status"]["lv"], data["user_status"]["stamina"],
                                      data["lv_status"]["pl_maxconsumption"]), (level, current, cap))

    def test_award_rejects_unrepresentable_next_threshold_before_writing(self):
        with core.transaction(self.db, CommanderTransaction) as tx:
            with self.assertRaises(OverflowError):
                commander_state.award_in_transaction(tx, "a", 2**31 - 101, self.commander, self.resources)
        with core.transaction(self.db, CommanderTransaction) as tx:
            self.assertEqual(tx.commander_experience("a"), 100)

    def test_existing_recovery_follows_persisted_commander_level(self):
        player_fixtures.mark_tutorial_complete(self.db, "a")
        rules = commander_state.recovery_rules(2, self.resources)
        with core.transaction(self.db, CommanderTransaction) as tx:
            recovery.initialize_in_transaction(tx, "a", rules, rules.stamina_max, 1, now=100)
        home_fixtures.update_recovery(self.db, "a", rules, resource="stamina", amount=10, now=100)
        data = self.project(now=250)
        self.assertEqual((data["user_status"]["stamina"], data["user_status"]["stm_need_sec"]),
                         (5, 30))
        with core.transaction(self.db, CommanderTransaction) as transaction:
            commander_state.award_in_transaction(
                transaction, "a", 121, self.commander, self.resources, now=250)
        data = self.project(now=300)
        self.assertEqual((data["user_status"]["lv"], data["lv_status"]["pl_maxconsumption"],
                          data["user_status"]["stamina"], data["user_status"]["bp_max"]),
                         (3, 16, 6, 3))
        self.assertEqual(data["lv_status"]["pl_maxfriend"], 50)
        self.assertEqual(data["rec_stm_h"], 20)

    def test_level_bonus_stops_at_six_and_does_not_bank_recovery_time(self):
        rules = commander_state.recovery_rules(2, self.resources)
        with core.transaction(self.db, CommanderTransaction) as tx:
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
        with core.transaction(self.db, CommanderTransaction) as transaction:
            transaction.save_commander_experience("a", 2 ** 100)
        with self.assertRaises(OverflowError):
            self.project()
        with core.transaction(self.db, CommanderTransaction) as transaction:
            self.assertEqual(transaction.commander_experience("a"), 2 ** 100)
            transaction.save_commander_experience("a", 100)
            player_fixtures.remove_wallet(transaction, "a")
        with self.assertRaisesRegex(LookupError, "wallet"):
            self.project()

    def test_incompatible_recovery_policy_is_not_silently_migrated(self):
        player_fixtures.mark_tutorial_complete(self.db, "a")
        old = commander_state.recovery_rules(4, self.resources)
        with core.transaction(self.db, CommanderTransaction) as tx:
            recovery.initialize_in_transaction(tx, "a", old, old.stamina_max, 1, now=100)
        with self.assertRaises(recovery.RecoveryConflict):
            self.project(now=200)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            self.assertEqual(transaction.read("a")[4], old.stamina_max)

    def test_formal_bp_is_shared_by_tutorial_spending_retries_and_home(self):
        rules = commander_state.recovery_rules(2, self.resources)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            recovery.initialize_in_transaction(transaction, "a", rules, 10, 3, now=100)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: tutorial.consume_bp(
                self.db, "a", self.commander, self.resources, now=100), range(6)))
        self.assertEqual(results, [{"m_bp_rec_all": 3600}] * 6)
        self.assertEqual(self.project()["user_status"]["bp"], 2)
        result = tutorial.boss_result(self.db, "a", 10, 1.0)
        self.assertEqual(result, (2, 90, dict(pl_lv=2, pl_nextexp=220, pl_maxconsumption=15,
                                             pl_maxcost=51, pl_maxfriend=50)))
        self.assertEqual(tutorial.boss_result(self.db, "a", 10, 1.0), result)
        self.assertIsNone(tutorial.boss_result(self.db, "a", 11, 1.0))
        self.assertTrue(player_fixtures.mark_tutorial_complete(self.db, "a"))
        self.assertEqual(self.project()["user_status"]["bp"], 2)
        self.assertEqual(self.project(now=3700)["user_status"]["bp"], 3)

    def test_tutorial_resource_receipt_failure_rolls_back_spend(self):
        rules = commander_state.recovery_rules(2, self.resources)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            recovery.initialize_in_transaction(transaction, "a", rules, 10, 3, now=100)
        with mock.patch.object(CommanderTransaction, "record_tutorial_resource_use",
                               side_effect=RuntimeError("receipt failed")):
            with self.assertRaises(RuntimeError):
                tutorial.consume_bp(self.db, "a", self.commander, self.resources, now=100)
        self.assertEqual(self.project()["user_status"]["bp"], 3)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            self.assertIsNone(transaction.tutorial_resource_use("a"))
