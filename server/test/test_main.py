import logging
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SERVER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_DIR / "account_service"))

import app
import main as server_main


class MainServerTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(logging.getLogger(), "addHandler")
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(server_main.logging, "basicConfig")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_launcher_initializes_real_server_with_configured_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "UI").mkdir()
            (runtime / "UI" / "sample.assetbundle").write_bytes(b"resource")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            (runtime / "resource-root.txt").write_text(str(runtime), encoding="utf-8")
            with (mock.patch.object(app, "signed_protocol_address"),
                  mock.patch.object(app.AccountServer, "serve_forever") as serve,
                  mock.patch.object(server_main.logging, "basicConfig")):
                server_main.main(runtime, port=0)
            serve.assert_called_once()

    def test_launcher_uses_configured_runtime_and_closes_server(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            server = mock.Mock()
            with (mock.patch.object(app, "signed_protocol_address"),
                  mock.patch.object(app, "AccountServer", return_value=server) as create,
                  mock.patch.object(server_main, "ResourceCatalog") as catalog,
                  mock.patch.object(server_main.logging, "basicConfig"),
                  mock.patch.object(server_main.service, "load_config", return_value=()),
                  mock.patch.object(server_main.service, "load_character_catalog", return_value=None),
                  mock.patch.object(server_main.story_gifts, "load_catalog", return_value={})):
                server_main.main(runtime)
            self.assertEqual(create.call_args.args[0], ("127.0.0.1", 53184))
            self.assertTrue(create.call_args.kwargs["signed_protocol_enabled"])
            self.assertEqual(server.resource_catalog, catalog.return_value)
            self.assertIs(server.RequestHandlerClass, server_main.ServerHandler)
            server.serve_forever.assert_called_once()
            server.server_close.assert_called_once()

    def test_default_runtime_is_derived_from_server_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            server_dir = Path(directory) / "server"
            server_dir.mkdir()
            with (mock.patch.object(server_main, "SERVER_DIR", server_dir),
                  mock.patch.object(app, "AccountServer") as create,
                  mock.patch.object(server_main.service, "load_character_catalog", return_value=None)):
                server_main.main()
            self.assertEqual(create.call_args.args[1],
                             str(server_dir.parent / "runtime" / "resource-candidate-53184.sqlite"))

    def test_explicit_definition_arguments_reach_server(self):
        with tempfile.TemporaryDirectory() as directory:
            with (mock.patch.object(app, "AccountServer") as create,
                  mock.patch.object(server_main.service, "load_character_catalog",
                                    return_value=mock.sentinel.characters) as characters,
                  mock.patch.object(server_main.tutorial_catalog, "load",
                                    return_value=mock.sentinel.tutorials) as tutorials,
                  mock.patch.object(server_main.story_gifts, "load_catalog",
                                    return_value=mock.sentinel.gifts) as gifts):
                server_main.main(directory, character_catalog_path="characters",
                                 tutorial_catalog_path="tutorials", story_gift_path="gifts",
                                 recovery_rules=mock.sentinel.rules)
            characters.assert_called_once_with("characters")
            tutorials.assert_called_once_with("tutorials", mock.sentinel.characters)
            gifts.assert_called_once_with("gifts")
            self.assertIs(create.call_args.kwargs["character_catalog"], mock.sentinel.characters)
            self.assertIs(create.call_args.kwargs["tutorial_definitions"], mock.sentinel.tutorials)
            self.assertIs(create.call_args.kwargs["story_gift_catalog"], mock.sentinel.gifts)
            self.assertIs(create.call_args.kwargs["recovery_rules"], mock.sentinel.rules)

    def test_direct_watcher_enables_console_logging(self):
        with tempfile.TemporaryDirectory() as directory:
            with (mock.patch.object(app, "AccountServer"),
                  mock.patch.object(server_main.logging, "basicConfig"),
                  mock.patch.object(server_main.logging, "getLogger") as get_logger,
                  mock.patch.object(server_main.logging, "StreamHandler") as stream,
                  mock.patch.object(server_main.service, "load_config", return_value=()),
                  mock.patch.object(server_main.service, "load_character_catalog", return_value=None),
                  mock.patch.object(server_main.story_gifts, "load_catalog", return_value={})):
                server_main.main(directory)
            stream.assert_called_once_with(server_main.sys.stdout)
            get_logger.return_value.addHandler.assert_called_once_with(stream.return_value)

    def test_launcher_creates_database_without_external_resource_or_key_files(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / "runtime"
            with (mock.patch.object(app.AccountServer, "serve_forever"),
                  mock.patch.object(server_main.logging, "basicConfig")):
                server_main.main(runtime)
            db = runtime / "resource-candidate-53184.sqlite"
            self.assertTrue(db.is_file())
            import database
            database.create_save(db, "signed-user", 42)
            self.assertTrue(database.save_exists(db, "signed-user"))
            self.assertFalse((runtime / "original-cipher.key").exists())
            self.assertFalse((runtime / "original-signature.key").exists())

    def test_partial_original_protocol_key_pair_fails_and_preserves_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            key = runtime / "original-cipher.key"
            key.write_bytes(b"existing key material")
            with self.assertRaisesRegex(FileNotFoundError, "both original protocol key files"):
                server_main.main(runtime)
            self.assertEqual(key.read_bytes(), b"existing key material")

    def test_protocol_keys_are_loaded_from_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "original-cipher.key").write_bytes(b"cipher")
            (runtime / "original-signature.key").write_bytes(b"signature")
            with mock.patch.object(app, "AccountServer") as create:
                server_main.main(runtime)
            self.assertEqual(create.call_args.kwargs["original_config"], (b"cipher", b"signature", 63000))
            (runtime / "original-cipher.key").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "must not be empty"):
                server_main.main(runtime)

    def test_partial_resource_catalog_configuration_fails_clearly(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "resource-root.txt").write_text(directory, encoding="utf-8")
            with self.assertRaisesRegex(FileNotFoundError, "both asset lists"):
                server_main.main(runtime)

    def test_private_diagnostics_and_collection_files_are_passed_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            private = runtime / "private"
            private.mkdir()
            (private / "enable-diagnostics").touch()
            with self.assertRaisesRegex(FileNotFoundError, "诊断日志文件不存在"):
                server_main.main(runtime)
            diagnostic = private / "requests.jsonl"
            diagnostic.touch()
            user_file = private / "collection-test-user.txt"
            user_file.write_text("test-user", encoding="utf-8")
            with mock.patch.object(app, "AccountServer") as create:
                server_main.main(runtime)
            self.assertEqual(create.call_args.kwargs["diagnostic_path"], diagnostic)
            self.assertEqual(create.call_args.kwargs["collection_user_path"], user_file)

    def test_explicit_private_files_are_validated_and_loaded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            diagnostic = root / "requests.jsonl"
            diagnostic.touch()
            user_file = root / "collection-test-user.txt"
            user_file.write_text("test-user", encoding="utf-8")
            with (mock.patch.object(app, "signed_protocol_address", return_value=True),
                  mock.patch.object(app.ThreadingHTTPServer, "__init__", return_value=None)):
                server = app.AccountServer(("127.0.0.1", 53184), root / "save.sqlite",
                                           signed_protocol_enabled=True, diagnostic_path=diagnostic,
                                           collection_user_path=user_file)
                self.assertEqual(server.collection_override_user, "test-user")
                self.assertIsNotNone(server.diagnostic_stream)
                server.diagnostic_stream.close()
                user_file.write_text("bad\nuser", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "invalid full collection test user"):
                    app.AccountServer(("127.0.0.1", 53184), root / "save.sqlite",
                                      signed_protocol_enabled=True, collection_user_path=user_file)
                with self.assertRaisesRegex(ValueError, "diagnostic log requires"):
                    app.AccountServer(("127.0.0.1", 53184), root / "save.sqlite",
                                      signed_protocol_enabled=True, diagnostic_path="relative.log")

    def test_reverse_access_remains_loopback_only(self):
        handler = object.__new__(server_main.ServerHandler)
        handler.server = SimpleNamespace(server_address=("127.0.0.1", 53184), listener_host="127.0.0.1")
        handler.client_address = ("127.0.0.1", 1234)
        handler.headers = Message()
        handler.headers["Host"] = "localhost:53164"
        self.assertIsNone(handler.loopback_access(allow_adb_reverse=True))
        handler.headers.replace_header("Host", "127.0.0.1:53164")
        self.assertIsNone(handler.loopback_access(allow_adb_reverse=True))
        handler.headers["Origin"] = "https://example.invalid"
        self.assertEqual(handler.loopback_access(allow_adb_reverse=True), 403)


if __name__ == "__main__":
    unittest.main()
