import tempfile
import unittest
from pathlib import Path

import database.player
import mobage_account as sdk


class MobageAccountTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "users.sqlite"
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
        database.player.create_save(self.db, "1", 20)
        a = sdk.login(self.db, "a", "Alice", "1")
        b = sdk.login(self.db, "b", "Bob", "1")
        self.assertEqual(b["nickname"], "Alice")
        self.assertNotEqual(sdk.login(self.db, "c", "Player")["user_id"], "1")
        with self.assertRaises(LookupError):
            sdk.login(self.db, "a", "Bob", "2")
        with self.assertRaises(LookupError):
            sdk.profile(self.db, "a", b["session_id"])
        sdk.logout(self.db, "a", a["session_id"])
        self.assertEqual(sdk.profile(self.db, "b", b["session_id"]), b)
        self.assertEqual(database.player.tutorial_character(self.db, "1"), 20)

    def test_rejects_invalid_identifiers(self):
        for bad in ("", " ", "x\x00", 42, "x" * 257):
            with self.assertRaises(ValueError):
                sdk.login(self.db, bad, "Player")
            with self.assertRaises(ValueError):
                sdk.login(self.db, "a", "Player", bad)
