import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from types import SimpleNamespace
from unittest import mock

import app
import accounts
import database
import service


class RemovedGameRoutesTests(unittest.TestCase):
    def test_removed_routes_and_current_dispatch_without_server(self):
        handler = object.__new__(app.AccountHandler)
        handler.server = SimpleNamespace(origins=("https://example.test",))
        handler.headers = {"Origin": "https://example.test"}
        handler.receive_body = mock.Mock()
        handler.respond = mock.Mock()
        handler.signed_protocol_post = mock.Mock()
        handler.session_request = mock.Mock()
        for method, path in (
            ("GET", "/api/v1/home"),
            ("PUT", "/api/v1/team"),
            ("POST", "/api/v1/battles"),
            ("POST", "/api/v1/battles/" + "a" * 32 + "/result"),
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
        handler.path = "/api/v1/session"
        handler.do_GET()
        handler.session_request.assert_called_once_with(False)
        handler.path = "/api/v1/accounts"
        handler.credentials = mock.Mock(return_value=("player", "password"))
        handler.server.db = "unused"
        handler.respond.reset_mock()
        with mock.patch.object(accounts, "register", return_value={"account_id": 1}) as register:
            handler.do_POST()
        register.assert_called_once_with("unused", "player", "password")
        handler.respond.assert_called_once_with(201, {"account_id": 1})

    def test_initialization_does_not_create_or_modify_old_tables(self):
        for existing in (False, True):
            with self.subTest(existing=existing), tempfile.TemporaryDirectory() as directory:
                db = os.path.join(directory, "test.sqlite")
                if existing:
                    with closing(sqlite3.connect(db)) as connection, connection:
                        connection.execute("CREATE TABLE game_profiles (value TEXT)")
                        connection.execute("CREATE TABLE game_battles (value TEXT)")
                        connection.execute("INSERT INTO game_profiles VALUES ('keep profile')")
                        connection.execute("INSERT INTO game_battles VALUES ('keep battle')")
                with (mock.patch.dict(os.environ, {}, clear=True),
                      mock.patch.object(app, "signed_protocol_address", return_value=True),
                      mock.patch.object(app.ThreadingHTTPServer, "__init__", return_value=None)):
                    app.AccountServer(("127.0.0.1", 53164), db, signed_protocol_enabled=True)
                accounts.register(db, "player", "password")
                self.assertIsNotNone(accounts.authenticate(db, "player", "password"))
                database.create_save(db, "signed-user", 42)
                self.assertTrue(database.save_exists(db, "signed-user"))
                with closing(sqlite3.connect(db)) as connection:
                    tables = {row[0] for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'")}
                    self.assertTrue({"accounts", "sessions", "player_saves"} <= tables)
                    if existing:
                        self.assertEqual(connection.execute("SELECT value FROM game_profiles").fetchall(),
                                         [("keep profile",)])
                        self.assertEqual(connection.execute("SELECT value FROM game_battles").fetchall(),
                                         [("keep battle",)])
                    else:
                        self.assertTrue({"game_profiles", "game_battles"}.isdisjoint(tables))
