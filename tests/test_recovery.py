import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from tests.mysql_instance import test_db
from threading import Event
from unittest import mock

from game import recovery
import database
import database.core
import database.player
import database.recovery
class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = test_db(self.directory.name)
        database.player.initialize_saves(self.db)
        recovery.initialize(self.db)
        self.rules = recovery.Rules(3, 10, 2, 20)
        database.player.create_save(self.db, "a", 123)
        database.player.mark_tutorial_complete(self.db, "a")

    def test_existing_tutorial_bp_is_migrated_without_inventing_elapsed_time(self):
        database.player.create_save(self.db, "consumed", 123)
        self.assertTrue(database.player.consume_tutorial_bp(self.db, "consumed"))
        database.player.mark_tutorial_complete(self.db, "consumed")
        state = recovery.update(self.db, "consumed", self.rules, now=100)
        self.assertEqual((state["stamina"], state["bp"], state["bp_next"], state["bp_full"]),
                         (3, 0, 20, 40))
        self.assertEqual(recovery.update(self.db, "consumed", self.rules, now=119)["bp"], 0)
        self.assertEqual(recovery.update(self.db, "consumed", self.rules, now=120)["bp"], 1)
        self.assertEqual(recovery.update(self.db, "consumed", self.rules, now=140)["bp"], 2)

    def test_consumption_recovers_on_intervals_and_caps_across_connections(self):
        state = recovery.update(self.db, "a", self.rules, resource="stamina", amount=2, now=100)
        self.assertEqual((state["stamina"], state["stamina_next"], state["stamina_full"]),
                         (1, 10, 20))
        state = recovery.update(self.db, "a", self.rules, now=115)
        self.assertEqual((state["stamina"], state["stamina_next"], state["stamina_full"]),
                         (2, 5, 5))
        state = recovery.update(self.db, "a", self.rules, now=200)
        self.assertEqual((state["stamina"], state["stamina_next"]), (3, 0))
        state = recovery.update(self.db, "a", self.rules, resource="stamina", amount=1, now=201)
        self.assertEqual((state["stamina"], state["stamina_next"]), (2, 10))

    def test_insufficient_resource_and_rule_change_do_not_mutate_state(self):
        recovery.update(self.db, "a", self.rules, resource="stamina", amount=3, now=100)
        with self.assertRaises(LookupError):
            recovery.update(self.db, "a", self.rules, resource="stamina", amount=2, now=110)
        with self.assertRaises(recovery.RecoveryConflict) as error:
            recovery.update(self.db, "a", recovery.Rules(4, 10, 2, 20), now=110)
        self.assertEqual(error.exception.reason, "recovery_policy_mismatch")
        with self.assertRaises(recovery.RecoveryConflict) as error:
            recovery.update(self.db, "a", self.rules, now=99)
        self.assertEqual(error.exception.reason, "recovery_clock_invalid")
        self.assertEqual(recovery.update(self.db, "a", self.rules, now=110)["stamina"], 1)

    def test_tutorial_and_missing_saves_are_not_initialized(self):
        database.player.create_save(self.db, "pending", 123)
        self.assertIsNone(recovery.update(self.db, "pending", self.rules, now=100))
        self.assertIsNone(recovery.update(self.db, "missing", self.rules, now=100))
        with database.recovery.recovery_transaction(self.db) as transaction:
            self.assertIsNone(transaction.read("pending"))
            self.assertIsNone(transaction.read("missing"))

    def test_existing_formal_resources_recover_during_tutorial_without_refill(self):
        database.player.create_save(self.db, "pending", 123)
        with database.recovery.recovery_transaction(self.db) as transaction:
            transaction.save("pending", 1, 100, 0, 100, (3, 10, 2, 20))
        state = recovery.update(self.db, "pending", self.rules, now=110)
        self.assertEqual((state["stamina"], state["bp"], state["bp_next"]), (2, 0, 10))
        self.assertTrue(database.player.tutorial_pending(self.db, "pending"))

    def test_concurrent_consumption_is_atomic(self):
        def spend(_):
            try:
                recovery.update(self.db, "a", self.rules, resource="stamina", amount=1, now=100)
                return True
            except LookupError:
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(spend, range(8)))
        self.assertEqual(sum(results), 3)
        self.assertEqual(recovery.update(self.db, "a", self.rules, now=100)["stamina"], 0)

    def test_commander_cap_increase_preserves_progress_without_refill(self):
        old = recovery.Rules(3, 10, 3, 20)
        new = recovery.Rules(5, 10, 3, 20)
        recovery.update(self.db, "a", old, resource="stamina", amount=2, now=100)
        with database.recovery.recovery_transaction(self.db) as transaction:
            recovery.increase_stamina_limit_in_transaction(transaction, "a", old, new, now=105)
            self.assertEqual(transaction.read("a")[:4], (1, 100, 1, 100))
            recovery.increase_stamina_limit_in_transaction(transaction, "a", old, new, now=105)
        result = recovery.update(self.db, "a", new, now=105)
        self.assertEqual((result["stamina"], result["stamina_next"], result["bp_max"]), (1, 5, 3))
        self.assertEqual(recovery.update(self.db, "a", new, now=110)["stamina"], 2)

    def test_full_stamina_starts_new_timer_at_increase_not_old_full_anchor(self):
        old = recovery.Rules(3, 10, 3, 20)
        new = recovery.Rules(4, 10, 3, 20)
        recovery.update(self.db, "a", old, now=100)
        with database.recovery.recovery_transaction(self.db) as transaction:
            recovery.increase_stamina_limit_in_transaction(transaction, "a", old, new, now=200)
        state = recovery.update(self.db, "a", new, now=200)
        self.assertEqual((state["stamina"], state["stamina_next"], state["bp_max"]), (3, 10, 3))
        self.assertEqual(recovery.update(self.db, "a", new, now=210)["stamina"], 4)

    def test_expired_recovery_does_not_accrue_past_old_cap_before_increase(self):
        old = recovery.Rules(3, 10, 3, 20)
        new = recovery.Rules(5, 10, 3, 20)
        recovery.update(self.db, "a", old, resource="stamina", amount=2, now=100)
        with database.recovery.recovery_transaction(self.db) as transaction:
            recovery.increase_stamina_limit_in_transaction(transaction, "a", old, new, now=200)
        state = recovery.update(self.db, "a", new, now=200)
        self.assertEqual((state["stamina"], state["stamina_next"]), (3, 10))
        self.assertEqual(recovery.update(self.db, "a", new, now=210)["stamina"], 4)

    def test_cap_increase_is_transactional_and_rejects_other_policy_changes(self):
        old = recovery.Rules(3, 10, 3, 20)
        new = recovery.Rules(4, 10, 3, 20)
        recovery.update(self.db, "a", old, resource="stamina", amount=1, now=100)
        with self.assertRaises(RuntimeError):
            with database.recovery.recovery_transaction(self.db) as transaction:
                recovery.increase_stamina_limit_in_transaction(transaction, "a", old, new, now=105)
                raise RuntimeError("abort level award")
        self.assertEqual(recovery.update(self.db, "a", old, now=105)["stamina"], 2)
        with database.recovery.recovery_transaction(self.db) as transaction:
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
        recovery.update(self.db, "a", self.rules, now=100)
        with database.core.connect(self.db) as connection:
            connection.execute("CREATE TABLE battle_test (user_id TEXT NOT NULL)")
            self.addCleanup(self.drop_battle_table)
        with self.assertRaisesRegex(RuntimeError, "battle failed"):
            with database.core.connect(self.db) as connection:
                connection.execute("START TRANSACTION")
                with connection:
                    transaction = database.recovery.RecoveryTransaction(connection)
                    state = recovery.update_in_transaction(
                        transaction, "a", self.rules, resource="bp", amount=1, now=110)
                    self.assertEqual(state["bp"], 0)
                    connection.execute("INSERT INTO battle_test VALUES (?)", ("a",))
                    raise RuntimeError("battle failed")
        self.assertEqual(recovery.update(self.db, "a", self.rules, now=110)["bp"], 1)
        with database.core.connect(self.db) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM battle_test").fetchone()[0], 0)

        with database.core.connect(self.db) as connection:
            connection.execute("START TRANSACTION")
            with connection:
                transaction = database.recovery.RecoveryTransaction(connection)
                state = recovery.update_in_transaction(
                    transaction, "a", self.rules, resource="bp", amount=1, now=110)
                self.assertEqual(state["bp"], 0)
                connection.execute("INSERT INTO battle_test VALUES (?)", ("a",))
                with self.assertRaises(LookupError):
                    recovery.update_in_transaction(
                        transaction, "a", self.rules, resource="bp", amount=1, now=110)
        self.assertEqual(recovery.update(self.db, "a", self.rules, now=110)["bp"], 0)
        with database.core.connect(self.db) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM battle_test").fetchone()[0], 1)

    def test_clock_is_read_after_acquiring_the_write_lock(self):
        acquiring = Event()
        transaction = database.recovery.recovery_transaction

        @contextmanager
        def observed_transaction(path):
            acquiring.set()
            with transaction(path) as locked:
                yield locked

        with (ThreadPoolExecutor(max_workers=1) as pool,
              mock.patch.object(database.recovery, "recovery_transaction", side_effect=observed_transaction),
              mock.patch.object(recovery.server_clock, "unix_seconds", return_value=100) as clock):
            with transaction(self.db):
                result = pool.submit(recovery.update, self.db, "a", self.rules)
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
