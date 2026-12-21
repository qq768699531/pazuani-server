"""RDS integration checks run only on a disposable MySQL 8 loopback schema."""
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

import database.core
import database.player
from database import definitions
from database.paths import DatabasePaths
import mobage_account


class MySQLTests(unittest.TestCase):
    def test_runtime_table_provisioning_is_limited_to_known_additions(self):
        from unittest import mock
        from database.mysql_store import MYSQL, Pool, TABLES
        pool = mock.MagicMock()
        cursor = pool.lease.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        additions = {"chara_boost", "chara_boost_revision", "login_rewards",
                       "gift_campaigns", "gift_rewards", "gift_revision", "gift_materials"}
        for missing in (additions, additions | {"character_instances"}, set()):
            cursor.reset_mock()
            cursor.fetchall.return_value = [(t, "InnoDB") for t in TABLES - missing]
            Pool.ensure_runtime_tables(pool)
            created = [call.args[0] for call in cursor.execute.call_args_list if call.args[0].startswith("CREATE")]
            self.assertEqual(created, [MYSQL["initialize_" + name] for name in sorted(additions)]
                             if missing == additions else [])

    def test_placeholder_order(self):
        from database.mysql_store import _bind
        self.assertEqual(_bind("SELECT ?2,?1,?2,? WHERE 'x' LIKE 'x%'"),
                         ("SELECT %s,%s,%s,%s WHERE 'x' LIKE 'x%%'", [1, 0, 1, 2]))

    def test_remote_requires_ca(self):
        from database.mysql_store import Pool
        with self.assertRaises(ValueError):
            Pool(host="example.invalid", port=3306, user="test", password="test", database="test")

    @unittest.skipUnless(os.environ.get("PAZUANI_TEST_MYSQL_PASSWORD"), "needs isolated MySQL")
    def test_concurrent_login_and_rollback(self):
        from database.mysql_store import Pool
        pool = Pool(host="127.0.0.1", port=int(os.environ["PAZUANI_TEST_MYSQL_PORT"]),
                    user=os.environ["PAZUANI_TEST_MYSQL_USER"], database="pazuani_test",
                    password=os.environ["PAZUANI_TEST_MYSQL_PASSWORD"])
        self.addCleanup(pool.close)
        pool.verify(initialize=True)
        with tempfile.TemporaryDirectory() as root:
            paths = DatabasePaths(Path(root) / "users.sqlite", Path(root) / "definitions.sqlite", pool)
            import story_progress
            self.assertTrue(definitions.read(paths)[0])
            self.assertTrue(story_progress.parts(paths, None))
            self.assertGreater(len(story_progress.characters(paths)), 1)
            domain = "character_initial_values"
            rules = definitions.read_rules(paths, domain)
            with self.assertRaises(RuntimeError):
                with database.core._write_transaction(paths) as db:
                    definitions.write_rules(db, domain, {"mixed": [1, 0.5, "text"]})
                    self.assertEqual(definitions.read_rules(db, domain), {"mixed": [1, 0.5, "text"]})
                    raise RuntimeError("abort")
            self.assertEqual(definitions.read_rules(paths, domain), rules)
            self.assertFalse(paths.definitions.exists())
            database.player.initialize_saves(paths)
            prefix = uuid.uuid4().hex
            def login(index):
                return mobage_account.login(paths, prefix + str(index), "Test")["user_id"]
            with ThreadPoolExecutor(max_workers=6) as workers:
                ids = list(workers.map(login, range(10)))
                self.assertEqual(len(set(ids)), 10)
                self.assertEqual(len(set(workers.map(login, [20] * 6))), 1)
            self.assertFalse(paths.users.exists())
            with self.assertRaises(RuntimeError):
                with database.core._write_transaction(paths) as db:
                    db.execute(database.core._sql("create_save_01"), (ids[0], 1))
                    raise RuntimeError("abort")
            self.assertFalse(database.player.save_exists(paths, ids[0]))
            # Return a reader first, then publish a change from another connection.
            with pool.lease() as writer, writer.cursor() as cursor:
                self.assertFalse(database.player.save_exists(paths, ids[0]))
                cursor.execute("INSERT INTO player_saves VALUES (%s,1)", (ids[0],))
                writer.commit()
                self.assertTrue(database.player.save_exists(paths, ids[0]))
            with self.assertRaises(sqlite3.IntegrityError):
                with database.core._write_transaction(paths) as db:
                    db.execute("INSERT INTO mobage_accounts(user_id) VALUES (?)", (int(ids[0]),))
