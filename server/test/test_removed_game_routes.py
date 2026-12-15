import base64
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from email.message import Message
from types import SimpleNamespace
from urllib.parse import urlencode
from unittest import mock

import app
import database
import service
import wire_protocol


class RemovedGameRoutesTests(unittest.TestCase):
    def test_removed_routes_and_current_dispatch_without_server(self):
        handler = object.__new__(app.AccountHandler)
        handler.server = SimpleNamespace()
        handler.headers = {"Origin": "https://example.test"}
        handler.receive_body = mock.Mock()
        handler.respond = mock.Mock()
        handler.signed_protocol_post = mock.Mock()
        for method, path in (
            ("GET", "/api/v1/home"),
            ("PUT", "/api/v1/team"),
            ("POST", "/api/v1/battles"),
            ("POST", "/api/v1/battles/" + "a" * 32 + "/result"),
            ("POST", "/api/accounts"),
            ("POST", "/api/v1/sessions"),
            ("POST", "/local/identities"),
            ("POST", "/local/sessions"),
            ("GET", "/api/v1/session"),
            ("GET", "/local/test-session"),
            ("DELETE", "/api/session"),
        ):
            with self.subTest(method=method, path=path):
                handler.path = path
                handler.respond.reset_mock()
                getattr(handler, "do_" + method)()
                handler.respond.assert_called_once_with(404, {"error": "not found"})
                handler.respond.reset_mock()
                handler.do_OPTIONS()
                handler.respond.assert_called_once_with(403, {"error": "origin not allowed"})

        handler.path = service.HOME_PARAM_PATH
        handler.do_POST()
        handler.signed_protocol_post.assert_called_once_with()

    def test_signed_user_id_is_the_save_key_without_device_mapping(self):
        with tempfile.TemporaryDirectory() as directory:
            db = os.path.join(directory, "test.sqlite")
            database.initialize_saves(db)
            database.create_save(db, "alice", 42)
            database.create_save(db, "001", 42)
            handler = object.__new__(app.AccountHandler)
            cipher, signature = b"cipher", b"signature"
            handler.server = SimpleNamespace(
                db=db, original_config=(cipher, signature, 63000),
                character_catalog=None, tutorial_definitions=None)
            handler.path = service.SAVE_CHECK_PATH
            handler.signed_protocol_available = mock.Mock(return_value=True)
            handler.original_response = mock.Mock()
            handler.respond = mock.Mock()

            def request(user_id, device_id, invalid_signature=False):
                payload = json.dumps({"user_id": user_id, "device_id": device_id,
                                      "session_id": "test"}, separators=(",", ":"))
                encrypted = base64.b64encode(
                    wire_protocol.transform(payload.encode(), cipher)).decode("ascii")
                signed = "invalid" if invalid_signature else wire_protocol.sign(payload, signature)
                handler.request_body = urlencode({"data": encrypted, "signature": signed}).encode("ascii")
                handler.headers = Message()
                handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
                handler.headers["Content-Length"] = str(len(handler.request_body))
                handler.original_response.reset_mock()
                handler.respond.reset_mock()
                handler.signed_protocol_post()
                if invalid_signature:
                    handler.respond.assert_called_once_with(400, {"error": "invalid request"})
                    handler.original_response.assert_not_called()
                    return None
                encoded = handler.original_response.call_args.args[0]
                decoded = wire_protocol.transform(base64.b64decode(encoded), cipher).decode()
                return json.loads(decoded.split("\n", 2)[2])

            self.assertEqual(request("alice", "device-a"), {"result": 1})
            self.assertEqual(request("alice", "device-b"), {"result": 1})
            handler.server = SimpleNamespace(
                db=db, original_config=(cipher, signature, 63000),
                character_catalog=None, tutorial_definitions=None)
            self.assertEqual(request("alice", "device-a"), {"result": 1})
            self.assertEqual(request("bob", "device-a"), {"result": 0})
            self.assertEqual(request("001", "device-a"), {"result": 1})
            self.assertEqual(request("1", "device-a"), {"result": 0})
            request("alice", "device-a", invalid_signature=True)

    def test_initialization_does_not_create_or_modify_old_tables(self):
        for existing in (False, True):
            with self.subTest(existing=existing), tempfile.TemporaryDirectory() as directory:
                db = os.path.join(directory, "test.sqlite")
                legacy_tables = ("accounts", "sessions", "device_identities", "device_sessions",
                                 "game_profiles", "game_battles")
                if existing:
                    with closing(sqlite3.connect(db)) as connection, connection:
                        for table in legacy_tables:
                            connection.execute(f"CREATE TABLE {table} (value TEXT)")
                            connection.execute(f"INSERT INTO {table} VALUES (?)", (f"keep {table}",))
                with (mock.patch.dict(os.environ, {}, clear=True),
                      mock.patch.object(app, "signed_protocol_address", return_value=True),
                      mock.patch.object(app.ThreadingHTTPServer, "__init__", return_value=None)):
                    app.AccountServer(("127.0.0.1", 53164), db, signed_protocol_enabled=True)
                database.create_save(db, "signed-user", 42)
                self.assertTrue(database.save_exists(db, "signed-user"))
                with closing(sqlite3.connect(db)) as connection:
                    tables = {row[0] for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'")}
                    self.assertIn("player_saves", tables)
                    if existing:
                        for table in legacy_tables:
                            self.assertEqual(connection.execute(f"SELECT value FROM {table}").fetchall(),
                                             [(f"keep {table}",)])
                    else:
                        self.assertTrue(set(legacy_tables).isdisjoint(tables))
