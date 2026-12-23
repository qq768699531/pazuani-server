"""Concurrency and rollback checks on a disposable MySQL 8 instance."""
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

import database.core
import database.player
from tests.mysql_instance import test_db
from database import definitions
from game import mobage_account


class MySQLIntegrationTests(unittest.TestCase):
    def test_concurrent_login_and_rollback(self):
        with tempfile.TemporaryDirectory() as root:
            paths = test_db(root)
            pool = paths.mysql
            from game import story_progress
            self.assertTrue(definitions.read(paths)[0])
            self.assertTrue(story_progress.parts(paths, None))
            self.assertGreater(len(story_progress.characters(paths)), 1)
            from database import story_store
            original = story_store.edits(paths)
            version = original["revision"]
            story_store.save(paths, original, version)
            with self.assertRaisesRegex(ValueError, "剧情已被"):
                story_store.save(paths, original, version)
            self.assertEqual(story_store.edits(paths), dict(original, revision=version + 1))
            domain = "character_initial_values"
            rules = definitions.read_rules(paths, domain)
            with self.assertRaises(RuntimeError):
                with database.core._write_transaction(paths) as db:
                    definitions.write_rules(db, domain, {"mixed": [1, 0.5, "text"]})
                    self.assertEqual(definitions.read_rules(db, domain), {"mixed": [1, 0.5, "text"]})
                    raise RuntimeError("abort")
            self.assertEqual(definitions.read_rules(paths, domain), rules)
            database.player.initialize_saves(paths)
            prefix = uuid.uuid4().hex
            def login(index):
                return mobage_account.login(paths, prefix + str(index), "Test")["user_id"]
            with ThreadPoolExecutor(max_workers=6) as workers:
                ids = list(workers.map(login, range(10)))
                self.assertEqual(len(set(ids)), 10)
                self.assertEqual(len(set(workers.map(login, [20] * 6))), 1)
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
            with self.assertRaises(database.core.StorageConflict):
                with database.core._write_transaction(paths) as db:
                    db.execute("INSERT INTO mobage_accounts(user_id) VALUES (?)", (int(ids[0]),))
