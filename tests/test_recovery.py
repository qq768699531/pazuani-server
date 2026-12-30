from game import tutorial as tutorial_rules
from database.commander import CommanderTransaction
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from tests import home_fixtures, player_fixtures
from tests.mysql_instance import test_db
from threading import Event
from unittest import mock

from game import recovery
from database import core
import database
import database.core


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = test_db(self.directory.name)
        self.rules = recovery.Rules(3, 10, 2, 20)
        player_fixtures.create_save(self.db, "a", 123)
        player_fixtures.mark_tutorial_complete(self.db, "a")

    def initialize(self, rules):
        with core.transaction(self.db, CommanderTransaction) as tx:
            recovery.initialize_in_transaction(tx, "a", rules, rules.stamina_max, 1, now=100)

    def test_missing_recovery_is_not_refilled_after_tutorial(self):
        self.assertIsNone(home_fixtures.update_recovery(self.db, "a", self.rules, now=100))
        with core.transaction(self.db, CommanderTransaction) as tx:
            self.assertIsNone(tx.read("a"))

    def test_empty_bp_recovers_from_its_initial_anchor(self):
        player_fixtures.create_save(self.db, "consumed", 123)
        with core.transaction(self.db, CommanderTransaction) as tx:
            recovery.initialize_in_transaction(tx, "consumed", self.rules, 3, 0, now=100)
        player_fixtures.mark_tutorial_complete(self.db, "consumed")
        state = home_fixtures.update_recovery(self.db, "consumed", self.rules, now=100)
        self.assertEqual((state["stamina"], state["bp"], state["bp_next"], state["bp_full"]),
                         (3, 0, 20, 40))
        self.assertEqual(home_fixtures.update_recovery(self.db, "consumed", self.rules, now=119)["bp"], 0)
        self.assertEqual(home_fixtures.update_recovery(self.db, "consumed", self.rules, now=120)["bp"], 1)
        self.assertEqual(home_fixtures.update_recovery(self.db, "consumed", self.rules, now=140)["bp"], 2)

    def test_consumption_recovers_on_intervals_and_caps_across_connections(self):
        self.initialize(self.rules)
        state = home_fixtures.update_recovery(self.db, "a", self.rules, resource="stamina", amount=2, now=100)
        self.assertEqual((state["stamina"], state["stamina_next"], state["stamina_full"]),
                         (1, 10, 20))
        state = home_fixtures.update_recovery(self.db, "a", self.rules, now=115)
        self.assertEqual((state["stamina"], state["stamina_next"], state["stamina_full"]),
                         (2, 5, 5))
        state = home_fixtures.update_recovery(self.db, "a", self.rules, now=200)
        self.assertEqual((state["stamina"], state["stamina_next"]), (3, 0))
        state = home_fixtures.update_recovery(self.db, "a", self.rules, resource="stamina", amount=1, now=201)
        self.assertEqual((state["stamina"], state["stamina_next"]), (2, 10))

    def test_insufficient_resource_and_rule_change_do_not_mutate_state(self):
        self.initialize(self.rules)
        home_fixtures.update_recovery(self.db, "a", self.rules, resource="stamina", amount=3, now=100)
        with self.assertRaises(LookupError):
            home_fixtures.update_recovery(self.db, "a", self.rules, resource="stamina", amount=2, now=110)
        with self.assertRaises(recovery.RecoveryConflict) as error:
            home_fixtures.update_recovery(self.db, "a", recovery.Rules(4, 10, 2, 20), now=110)
        self.assertEqual(error.exception.reason, "recovery_policy_mismatch")
        with self.assertRaises(recovery.RecoveryConflict) as error:
            home_fixtures.update_recovery(self.db, "a", self.rules, now=99)
        self.assertEqual(error.exception.reason, "recovery_clock_invalid")
        self.assertEqual(home_fixtures.update_recovery(self.db, "a", self.rules, now=110)["stamina"], 1)

    def test_tutorial_and_missing_saves_are_not_initialized(self):
        player_fixtures.create_save(self.db, "pending", 123)
        self.assertIsNone(home_fixtures.update_recovery(self.db, "pending", self.rules, now=100))
        self.assertIsNone(home_fixtures.update_recovery(self.db, "missing", self.rules, now=100))
        with core.transaction(self.db, CommanderTransaction) as transaction:
            self.assertIsNone(transaction.read("pending"))
            self.assertIsNone(transaction.read("missing"))

    def test_existing_formal_resources_recover_during_tutorial_without_refill(self):
        player_fixtures.create_save(self.db, "pending", 123)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            transaction.save("pending", 1, 100, 0, 100, (3, 10, 2, 20))
        state = home_fixtures.update_recovery(self.db, "pending", self.rules, now=110)
        self.assertEqual((state["stamina"], state["bp"], state["bp_next"]), (2, 0, 10))
        self.assertEqual(tutorial_rules.title_state(self.db, "pending"), "pending")

    def test_concurrent_consumption_is_atomic(self):
        self.initialize(self.rules)
        def spend(_):
            try:
                home_fixtures.update_recovery(self.db, "a", self.rules, resource="stamina", amount=1, now=100)
                return True
            except LookupError:
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(spend, range(8)))
        self.assertEqual(sum(results), 3)
        self.assertEqual(home_fixtures.update_recovery(self.db, "a", self.rules, now=100)["stamina"], 0)

    def test_commander_cap_increase_preserves_progress_without_refill(self):
        old = recovery.Rules(3, 10, 3, 20)
        self.initialize(old)
        new = recovery.Rules(5, 10, 3, 20)
        home_fixtures.update_recovery(self.db, "a", old, resource="stamina", amount=2, now=100)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            recovery.increase_stamina_limit_in_transaction(transaction, "a", old, new, now=105)
            self.assertEqual(transaction.read("a")[:4], (1, 100, 1, 100))
            recovery.increase_stamina_limit_in_transaction(transaction, "a", old, new, now=105)
        result = home_fixtures.update_recovery(self.db, "a", new, now=105)
        self.assertEqual((result["stamina"], result["stamina_next"], result["bp_max"]), (1, 5, 3))
        self.assertEqual(home_fixtures.update_recovery(self.db, "a", new, now=110)["stamina"], 2)

    def test_full_stamina_starts_new_timer_at_increase_not_old_full_anchor(self):
        old = recovery.Rules(3, 10, 3, 20)
        self.initialize(old)
        new = recovery.Rules(4, 10, 3, 20)
        home_fixtures.update_recovery(self.db, "a", old, now=100)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            recovery.increase_stamina_limit_in_transaction(transaction, "a", old, new, now=200)
        state = home_fixtures.update_recovery(self.db, "a", new, now=200)
        self.assertEqual((state["stamina"], state["stamina_next"], state["bp_max"]), (3, 10, 3))
        self.assertEqual(home_fixtures.update_recovery(self.db, "a", new, now=210)["stamina"], 4)

    def test_expired_recovery_does_not_accrue_past_old_cap_before_increase(self):
        old = recovery.Rules(3, 10, 3, 20)
        self.initialize(old)
        new = recovery.Rules(5, 10, 3, 20)
        home_fixtures.update_recovery(self.db, "a", old, resource="stamina", amount=2, now=100)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            recovery.increase_stamina_limit_in_transaction(transaction, "a", old, new, now=200)
        state = home_fixtures.update_recovery(self.db, "a", new, now=200)
        self.assertEqual((state["stamina"], state["stamina_next"]), (3, 10))
        self.assertEqual(home_fixtures.update_recovery(self.db, "a", new, now=210)["stamina"], 4)

    def test_cap_increase_is_transactional_and_rejects_other_policy_changes(self):
        old = recovery.Rules(3, 10, 3, 20)
        self.initialize(old)
        new = recovery.Rules(4, 10, 3, 20)
        home_fixtures.update_recovery(self.db, "a", old, resource="stamina", amount=1, now=100)
        with self.assertRaises(RuntimeError):
            with core.transaction(self.db, CommanderTransaction) as transaction:
                recovery.increase_stamina_limit_in_transaction(transaction, "a", old, new, now=105)
                raise RuntimeError("abort level award")
        self.assertEqual(home_fixtures.update_recovery(self.db, "a", old, now=105)["stamina"], 2)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            with self.assertRaises(ValueError):
                recovery.increase_stamina_limit_in_transaction(
                    transaction, "a", old, recovery.Rules(4, 10, 2, 20), now=105)
            with self.assertRaises(recovery.RecoveryConflict):
                recovery.increase_stamina_limit_in_transaction(
                    transaction, "a", recovery.Rules(2, 10, 3, 20), new, now=105)
            with self.assertRaises(LookupError):
                recovery.increase_stamina_limit_in_transaction(transaction, "missing", old, new, now=105)

    def drop_battle_table(self):
        with database.core.connect(self.db) as db:
            db.execute("DROP TABLE battle_test")

    def test_outer_transaction_controls_commit_and_rollback(self):
        self.initialize(self.rules)
        home_fixtures.update_recovery(self.db, "a", self.rules, now=100)
        with database.core.connect(self.db) as connection:
            connection.execute("CREATE TABLE battle_test (user_id TEXT NOT NULL)")
            self.addCleanup(self.drop_battle_table)
        with self.assertRaisesRegex(RuntimeError, "battle failed"):
            with database.core.connect(self.db) as connection:
                connection.execute("START TRANSACTION")
                with connection:
                    transaction = CommanderTransaction(connection)
                    state = recovery.update_in_transaction(
                        transaction, "a", self.rules, resource="bp", amount=1, now=110)
                    self.assertEqual(state["bp"], 0)
                    connection.execute("INSERT INTO battle_test VALUES (%s)", ("a",))
                    raise RuntimeError("battle failed")
        self.assertEqual(home_fixtures.update_recovery(self.db, "a", self.rules, now=110)["bp"], 1)
        with database.core.connect(self.db) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM battle_test").fetchone()[0], 0)

        with database.core.connect(self.db) as connection:
            connection.execute("START TRANSACTION")
            with connection:
                transaction = CommanderTransaction(connection)
                state = recovery.update_in_transaction(
                    transaction, "a", self.rules, resource="bp", amount=1, now=110)
                self.assertEqual(state["bp"], 0)
                connection.execute("INSERT INTO battle_test VALUES (%s)", ("a",))
                with self.assertRaises(LookupError):
                    recovery.update_in_transaction(
                        transaction, "a", self.rules, resource="bp", amount=1, now=110)
        self.assertEqual(home_fixtures.update_recovery(self.db, "a", self.rules, now=110)["bp"], 0)
        with database.core.connect(self.db) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM battle_test").fetchone()[0], 1)

    def test_clock_is_read_after_acquiring_the_write_lock(self):
        self.initialize(self.rules)
        acquiring = Event()
        transaction = core.transaction

        @contextmanager
        def observed_transaction(path, model):
            acquiring.set()
            with transaction(path, model) as locked:
                yield locked

        with (ThreadPoolExecutor(max_workers=1) as pool,
              mock.patch.object(core, "transaction", side_effect=observed_transaction),
              mock.patch.object(recovery.server_clock, "unix_seconds", return_value=100) as clock):
            with transaction(self.db, CommanderTransaction):
                result = pool.submit(home_fixtures.update_recovery, self.db, "a", self.rules)
                self.assertTrue(acquiring.wait(5))
                clock.assert_not_called()
            self.assertEqual(result.result(timeout=5)["stamina"], 3)
            clock.assert_called_once_with()

    def test_rules_require_all_values_and_client_range(self):
        self.assertEqual(recovery.Rules(3, 10, 2, 20), self.rules)
        for invalid in ((0, 10, 2, 20), (-1, 10, 2, 20),
                        (3, 2147483647, 2, 20), (3, 3599, 2, 20)):
            with self.assertRaises(ValueError):
                recovery.Rules(*invalid)


if __name__ == "__main__":
    unittest.main()
