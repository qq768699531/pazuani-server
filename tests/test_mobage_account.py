import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

import database.core
import database.player
from tests.mysql_instance import test_db
from client import mobage_account as sdk


class MobageAccountTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = test_db(temp.name)
        database.player.initialize_saves(self.db)

    def test_login_persists_binding_and_name_without_creating_save(self):
        first = sdk.login(self.db, "device", "Player")
        self.assertEqual(sdk.profile(self.db, "device", first["session_id"]), first)
        self.assertFalse(database.player.save_exists(self.db, first["user_id"]))
        database.player.initialize_saves(self.db)
        second = sdk.login(self.db, "device", "Changed")
        self.assertEqual(second["user_id"], first["user_id"])
        self.assertEqual(second["nickname"], "Player")
        self.assertNotEqual(second["session_id"], first["session_id"])
        with self.assertRaises(LookupError):
            sdk.logout(self.db, "device", first["session_id"])
        self.assertEqual(sdk.logout(self.db, "device", second["session_id"]), {"status": "OK"})
        with self.assertRaises(LookupError):
            sdk.profile(self.db, "device", second["session_id"])
        self.assertEqual(sdk.login(self.db, "device", "New")["user_id"], first["user_id"])

    def test_explicit_test_account_preserves_save_and_separates_sessions(self):
        database.player.create_save(self.db, "100000000", 20)
        a = sdk.login(self.db, "a", "Alice", "100000000")
        b = sdk.login(self.db, "b", "Bob", "100000000")
        self.assertEqual(b["nickname"], "Alice")
        self.assertNotEqual(sdk.login(self.db, "c", "Player")["user_id"], "100000000")
        with self.assertRaises(LookupError):
            sdk.login(self.db, "a", "Bob", "100000001")
        with self.assertRaises(LookupError):
            sdk.profile(self.db, "a", b["session_id"])
        sdk.logout(self.db, "a", a["session_id"])
        self.assertEqual(sdk.profile(self.db, "b", b["session_id"]), b)
        self.assertEqual(database.player.tutorial_character(self.db, "100000000"), 20)

    def test_generated_id_skips_saved_and_bound_accounts(self):
        database.player.create_save(self.db, "100000008", 20)
        database.player.create_save(self.db, "999-helper", 20)
        self.assertEqual(sdk.login(self.db, "first", "Player")["user_id"], "100000009")
        sdk.login(self.db, "other", "Other", "100000040")
        database.player.initialize_saves(self.db)
        self.assertEqual(sdk.login(self.db, "device", "Player")["user_id"], "100000041")
        self.assertEqual(sdk.login(self.db, "first", "Player")["user_id"], "100000009")

    def test_concurrent_devices_get_distinct_sequential_ids(self):
        def register(i):
            return int(sdk.login(self.db, f"phone-{i}", "Player")["user_id"])

        with ThreadPoolExecutor(max_workers=4) as workers:
            self.assertEqual(sorted(workers.map(register, range(8))), list(range(100000000, 100000008)))

    def test_committed_id_is_not_reused_after_deletion_and_reopen(self):
        self.assertEqual(sdk.login(self.db, "first", "Player")["user_id"], "100000000")
        with database.core.connect(self.db) as connection:
            connection.execute("DELETE FROM mobage_devices")
            connection.execute("DELETE FROM account_display_names")
            connection.execute("DELETE FROM mobage_accounts")
            connection.commit()
        database.player.initialize_saves(self.db)
        self.assertEqual(sdk.login(self.db, "second", "Player")["user_id"], "100000001")

    def test_exhausted_range_does_not_wrap(self):
        sdk.login(self.db, "last", "Player", "999999999")
        with self.assertRaises(LookupError):
            sdk.login(self.db, "new", "Player")
        self.assertEqual(sdk.login(self.db, "last", "Player")["user_id"], "999999999")

    def test_rejects_invalid_identifiers(self):
        for bad in ("", " ", "x\x00", 42, "x" * 257):
            with self.assertRaises(ValueError):
                sdk.login(self.db, bad, "Player")
            with self.assertRaises(ValueError):
                sdk.login(self.db, "a", "Player", bad)
        for bad in ("0", "1", "99999999", "1000000000", "-1", "01", "１２", "guest", "2147483648", "9223372036854775807"):
            with self.subTest(user=bad), self.assertRaises(ValueError):
                sdk.login(self.db, "a", "Player", bad)
