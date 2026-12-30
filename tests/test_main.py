import base64
import json
import io
import logging
import socket
import tempfile
import unittest
from ctypes import c_float
from database.core import StorageConflict, StorageError
from tests.mysql_instance import seed_db, test_db
from .isolated_server import run as run_isolated
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import urlencode

SERVER_DIR = Path(__file__).resolve().parents[1]
from .isolated_server import endpoint

from game import account_handler
from game import account_server
from game import tutorial_fixture
from game import character_inventory
from game import character_definitions
import database
import database.character
import database.commander
import database.core
import database.player
import database.restaurant
from host import launcher as server_main
from database import definitions as definition_database
from game import service
from game import wire_protocol


class RequestDrainTests(unittest.TestCase):
    def test_close_waits_for_http_response_and_diagnostic(self):
        from http.client import HTTPConnection
        from threading import Event
        entered, release, draining = Event(), Event(), Event()

        class Handler(account_handler.AccountHandler):
            def do_GET(self):
                entered.set()
                if not release.wait(5):
                    raise TimeoutError
                self.send_response(204)
                self.end_headers()

        server = account_server.AccountServer(("127.0.0.1", 0), None)
        self.addCleanup(server.server_close)
        server.RequestHandlerClass = Handler
        stream = io.StringIO()
        stream.write = mock.Mock(wraps=stream.write)
        stream.flush = mock.Mock(wraps=stream.flush)
        stream.close = mock.Mock(wraps=stream.close)
        server.diagnostic_stream = stream
        client = HTTPConnection(*server.server_address, timeout=5)
        self.addCleanup(client.close)
        wait_for = server._requests.wait_for

        def observe(predicate, timeout):
            draining.set()
            return wait_for(predicate, timeout)

        with ThreadPoolExecutor(2) as workers, mock.patch.object(server._requests, "wait_for", observe):
            server.timeout = 4
            listener = workers.submit(server.handle_request)
            try:
                client.request("GET", "/drain")
                self.assertTrue(entered.wait(3))
                listener.result(timeout=3)
                close = workers.submit(server.server_close)
                self.assertTrue(draining.wait(3))
                self.assertFalse(close.done())
                stream.close.assert_not_called()
            finally:
                release.set()
            self.assertEqual(client.getresponse().status, 204)
            close.result(timeout=3)
        server.server_close()
        stream.write.assert_called_once()
        stream.flush.assert_called_once()
        stream.close.assert_called_once()
        self.assertTrue(stream.closed)

    def test_shutdown_timeout_logs_count_and_closes_diagnostics(self):
        server = account_server.AccountServer(("127.0.0.1", 0), None)
        self.addCleanup(server.server_close)
        server.drain_timeout = 0
        server.diagnostic_stream = stream = io.StringIO()
        stream.close = mock.Mock(wraps=stream.close)
        request, other = socket.socketpair()
        self.addCleanup(other.close)
        self.addCleanup(request.close)
        server._active.add(request)
        with self.assertLogs(level="WARNING") as logs:
            server.server_close()
        self.assertIn("1 active requests", logs.output[0])
        handler = object.__new__(account_handler.AccountHandler)
        handler.server = server
        handler.path = "/late"
        handler.command = "GET"
        handler.log_request(200)
        server.shutdown_request(request)
        self.assertFalse(server._active)
        stream.close.assert_called_once()


class MainServerTests(unittest.TestCase):
    def setUp(self):
        self.characters = {identifier: {"param": {}, "model_id": identifier} for identifier in (1, 5, 9)}
        patcher = mock.patch.object(logging.getLogger(), "addHandler")
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(server_main.logging, "basicConfig")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_configured_address_does_not_replace_default_listener_policy(self):
        with self.assertRaisesRegex(ValueError, "does not match configuration"):
            account_server.AccountServer(("127.0.0.1", 53184), None, signed_protocol_enabled=True,
                                         configured_address=("127.0.0.1", 53185))
        with self.assertRaisesRegex(ValueError, "signed protocol mode requires"):
            account_server.AccountServer(("127.0.0.1", 0), None, signed_protocol_enabled=True)

    def test_launcher_initializes_real_server_with_configured_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "resource" / "UI").mkdir(parents=True)
            (runtime / "resource" / "UI" / "sample.assetbundle").write_bytes(b"resource")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            original = account_server.signed_protocol_address

            def check_listener():
                self.assertIs(account_server.signed_protocol_address, original)
                self.assertFalse(original(("127.0.0.1", 0)))

            with (mock.patch.object(account_server.AccountServer, "serve_forever", side_effect=check_listener) as serve,
                  mock.patch.object(server_main.logging, "basicConfig")):
                run_isolated(runtime, port=0)
            serve.assert_called_once()

    def test_launcher_uses_configured_runtime_and_closes_server(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            server = mock.Mock()
            with (mock.patch.object(account_server, "AccountServer", return_value=server) as create,
                  mock.patch.object(server_main, "load_runtime_catalog",
                                    return_value=(None, mock.sentinel.catalog)),
                  mock.patch.object(server_main.logging, "basicConfig"),
                  mock.patch.object(server_main.service, "load_config", return_value=()),
                  mock.patch.object(server_main.service, "load_character_catalog", return_value=self.characters),
                  mock.patch.object(server_main.story_gifts, "load_catalog", return_value={})):
                run_isolated(runtime)
            self.assertEqual(create.call_args.args[0], ("127.0.0.1", 53184))
            self.assertTrue(create.call_args.kwargs["signed_protocol_enabled"])
            self.assertEqual(server.resource_catalog, mock.sentinel.catalog)
            self.assertIs(server.RequestHandlerClass, server_main.ServerHandler)
            server.serve_forever.assert_called_once()
            server.server_close.assert_called_once()

    def test_default_runtime_is_derived_from_server_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            server_dir = Path(directory) / "src"
            server_dir.mkdir()
            with (mock.patch.object(server_main, "SERVER_DIR", server_dir),
                  mock.patch.object(account_server, "AccountServer") as create,
                  mock.patch.object(server_main.service, "load_character_catalog", return_value=self.characters)):
                run_isolated()
            self.assertEqual(create.call_args.args[1].runtime,
                             server_dir.parent / "runtime")

    def test_explicit_definition_arguments_reach_server(self):
        with tempfile.TemporaryDirectory() as directory:
            with (mock.patch.object(account_server, "AccountServer") as create,
                  mock.patch.object(server_main.service, "load_character_catalog",
                                    return_value=self.characters) as characters,
                  mock.patch.object(server_main.tutorial_catalog, "load",
                                    return_value=mock.sentinel.tutorials) as tutorials,
                  mock.patch.object(server_main.story_gifts, "load_catalog",
                                    return_value=mock.sentinel.gifts) as gifts):
                run_isolated(directory, recovery_rules=mock.sentinel.rules)
            characters.assert_called_once_with(create.call_args.args[1])
            paths = create.call_args.args[1]
            self.assertEqual(paths.runtime, Path(directory))
            tutorials.assert_called_once_with(paths, self.characters)
            gifts.assert_called_once_with(paths)
            self.assertIs(create.call_args.kwargs["character_catalog"], self.characters)
            self.assertIs(create.call_args.kwargs["tutorial_definitions"], mock.sentinel.tutorials)
            self.assertIs(create.call_args.kwargs["story_gift_catalog"], mock.sentinel.gifts)
            self.assertIs(create.call_args.kwargs["recovery_rules"], mock.sentinel.rules)

    def test_direct_start_enables_console_logging(self):
        with tempfile.TemporaryDirectory() as directory:
            with (mock.patch.object(account_server, "AccountServer"),
                  mock.patch.object(server_main.logging, "basicConfig"),
                  mock.patch.object(server_main.logging, "getLogger") as get_logger,
                  mock.patch.object(server_main.logging, "StreamHandler") as stream,
                  mock.patch.object(server_main.service, "load_config", return_value=()),
                  mock.patch.object(server_main.service, "load_character_catalog", return_value=self.characters),
                  mock.patch.object(server_main.story_gifts, "load_catalog", return_value={})):
                run_isolated(directory)
            stream.assert_called_once_with(server_main.sys.stdout)
            get_logger.return_value.addHandler.assert_called_once_with(stream.return_value)

    @staticmethod
    def signed_request(server, path, payload, invalid_signature=False, capture_wire=False):
        handler = object.__new__(getattr(server, "RequestHandlerClass", account_handler.AccountHandler))
        handler.server = server
        handler.path = path
        cipher, signature, _ = server.original_config
        plaintext = json.dumps(payload, separators=(",", ":"))
        encrypted = base64.b64encode(wire_protocol.transform(plaintext.encode(), cipher)).decode()
        signed = "invalid" if invalid_signature else wire_protocol.sign(plaintext, signature)
        handler.request_body = urlencode({"data": encrypted, "signature": signed}).encode()
        handler.headers = Message()
        handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
        handler.headers["Content-Length"] = str(len(handler.request_body))
        handler.receive_body = mock.Mock()
        handler.signed_protocol_available = mock.Mock(return_value=True)
        if not capture_wire:
            handler.original_response = mock.Mock()
        handler.send_response = mock.Mock()
        handler.send_header = mock.Mock()
        handler.end_headers = mock.Mock()
        handler.wfile = io.BytesIO()
        handler.respond = mock.Mock(wraps=handler.respond)
        handler.do_POST()
        return handler

    @mock.patch("game.signed_dispatch.OPEN_PATHS", service.IMPLEMENTED_POST_PATHS)
    def test_isolated_character_settings_through_default_entry_offline(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "original-cipher.key").write_bytes(b"offline-test-cipher")
            (runtime / "original-signature.key").write_bytes(b"offline-test-signature")

            def exercise(server):
                self.assertEqual(len(server.character_catalog), 7547)
                user = {"user_id": "001", "session_id": "session", "device_id": "device"}
                other = {**user, "user_id": "1"}
                for identity in (user, other):
                    created = self.signed_request(server, service.SAVE_CREATE_PATH, {
                        **identity, "character_id": 0, "inviteCode": ""})
                    created.respond.assert_not_called()

                def request(path, payload):
                    handler = self.signed_request(server, path, payload, capture_wire=True)
                    handler.respond.assert_not_called()
                    handler.send_response.assert_called_once_with(200)
                    handler.send_header.assert_any_call("Content-Type", "text/plain; charset=utf-8")
                    handler.send_header.assert_any_call("Content-Length", str(len(handler.wfile.getvalue())))
                    decoded = wire_protocol.transform(
                        base64.b64decode(handler.wfile.getvalue()), server.original_config[0]).decode()
                    signature, header, body = decoded.split("\n", 2)
                    self.assertEqual(signature, wire_protocol.sign(header + "\n" + body,
                                                                   server.original_config[1]))
                    self.assertEqual(json.loads(header),
                                     {"id": 0, "statusCode": 200, "description": "", "bCompress": False})
                    return json.loads(body) if body else None

                get_path = "/~app03/v63000/request_user_stock_chara_setting_get.php"
                update_path = "/~app03/v63000/request_user_stock_chara_setting_update.php"
                query = {**user, "em_id": 1, "serial_no": 0}
                defaults = {"auto_sell": False, "auto_awake": False, "is_high_resolution": False,
                            "is_own": True, "is_restaurant": True, "manpuku_rate": 0.0}
                self.assertEqual(request(get_path, query), defaults)
                with database.restaurant.restaurant_transaction(server.db, write=True) as transaction:
                    transaction.update_restaurant_fullness(user["user_id"], 0.75)
                self.assertEqual(request(get_path, query), {**defaults, "manpuku_rate": 0.75})
                character_inventory.grant(
                    server.db, user["user_id"],
                    character_definitions.stock_character(server.character_catalog, 1, serial_no=1, db=seed_db()))
                self.assertEqual(request(get_path, {**query, "serial_no": 1}),
                                 {**defaults, "is_restaurant": False})
                self.assertEqual(request(get_path, {**query, "serial_no": 2}),
                                 {**defaults, "is_own": False, "is_restaurant": False})
                self.assertIsNone(request(update_path, {**user, "em_id": 1,
                                                       "auto_sell": True, "auto_awake": False}))
                self.assertEqual(request(get_path, query),
                                 {**defaults, "auto_sell": True, "manpuku_rate": 0.75})
                self.assertTrue(request(get_path, {**query, "serial_no": 1})["auto_sell"])
                self.assertEqual(request(get_path, {**other, "em_id": 1, "serial_no": 0}), defaults)
                self.assertFalse(request(get_path, {**query, "em_id": 2})["auto_sell"])
                self.assertIsNone(request(update_path, {**user, "em_id": 1,
                                                       "auto_sell": False, "auto_awake": True}))
                character_inventory.initialize(server.db)
                self.assertEqual(request(get_path, query),
                                 {**defaults, "auto_sell": False, "auto_awake": True,
                                  "manpuku_rate": 0.75})
                for path, payload in (
                    (get_path, {**query, "serial_no": True}),
                    (get_path, {**query, "serial_no": -1}),
                    (get_path, {**query, "em_id": 2 ** 31}),
                    (update_path, {**user, "em_id": 1, "auto_sell": True, "auto_awake": True}),
                    (update_path, {**user, "em_id": 1, "auto_sell": 1, "auto_awake": False}),
                ):
                    rejected = self.signed_request(server, path, payload)
                    rejected.respond.assert_called_once_with(400, {"error": "invalid request"})
                invalid = self.signed_request(server, update_path, {
                    **user, "em_id": 1, "auto_sell": False, "auto_awake": True}, True)
                invalid.respond.assert_called_once_with(400, {"error": "invalid request"})
                self.assertTrue(request(get_path, query)["auto_awake"])
                missing = self.signed_request(server, get_path, {**query, "user_id": "missing"})
                missing.respond.assert_called_once_with(409, {"error": "save unavailable"})
                database.player.create_save(server.db, "no-selection", 1)
                with database.character.character_inventory_transaction(server.db, write=True) as transaction:
                    transaction.begin_starter_save("no-instance", 0, 1)
                    transaction.initialize_commander_experience("no-instance", 0)
                    transaction.commit()
                for broken_user in ("no-selection", "no-instance"):
                    for path, payload in (
                        (get_path, {**query, "user_id": broken_user}),
                        (update_path, {**user, "user_id": broken_user, "em_id": 1,
                                       "auto_sell": True, "auto_awake": False}),
                    ):
                        broken = self.signed_request(server, path, payload)
                        broken.respond.assert_called_once_with(409, {"error": "starter character unavailable"})
                database.player.delete_save(server.db, user["user_id"])
                created = self.signed_request(server, service.SAVE_CREATE_PATH, {
                    **user, "character_id": 0, "inviteCode": ""})
                created.respond.assert_not_called()
                self.assertEqual(request(get_path, query), defaults)

            with (mock.patch.object(account_server.ThreadingHTTPServer, "__init__", return_value=None),
                  mock.patch.object(account_server.AccountServer, "serve_forever", autospec=True, side_effect=exercise),
                  mock.patch.object(account_server.AccountServer, "server_close")):
                run_isolated(runtime)

    def _assert_invalid_character_lists(self, server, query):
        for invalid in ("not json", "[true]", "[2147483648]", "{}", "[1.5]", None):
            with self.subTest(invalid=invalid):
                rejected = self.signed_request(server, service.CHARACTER_LIST_PATH, {
                    **query, "chara_id_list": invalid})
                rejected.respond.assert_called_once_with(400, {"error": "invalid request"})

    def _assert_home_responses(self, server, paths, requests):
        for path, request in zip(paths, requests):
            request.respond.assert_not_called()
            encoded = request.original_response.call_args.args[0]
            decoded = wire_protocol.transform(base64.b64decode(encoded),
                                              server.original_config[0]).decode()
            data = decoded.split("\n", 2)[2]
            if path == service.HOME_PARAM_PATH:
                self.assertEqual(json.loads(data)["name"], "Player")
            else:
                self.assertEqual(data, "")

    @mock.patch("game.signed_dispatch.OPEN_PATHS", service.IMPLEMENTED_POST_PATHS)
    def test_isolated_default_entry_creates_selected_inventory_through_signed_handler_offline(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "original-cipher.key").write_bytes(b"offline-test-cipher")
            (runtime / "original-signature.key").write_bytes(b"offline-test-signature")

            def exercise(server):
                self.assertEqual(len(server.character_catalog), 7547)
                starter_ids = (1, 5, 9)
                for selection, character_id in enumerate(starter_ids):
                    payload = {"user_id": f"00{selection}", "session_id": "test",
                               "device_id": "test", "character_id": selection, "inviteCode": ""}
                    invalid = self.signed_request(server, service.SAVE_CREATE_PATH, payload, True)
                    invalid.respond.assert_called_once_with(400, {"error": "invalid request"})
                    self.assertFalse(database.player.save_exists(server.db, payload["user_id"]))
                    for device in ("test", "different-device"):
                        created = self.signed_request(
                            server, service.SAVE_CREATE_PATH, {**payload, "device_id": device})
                        created.respond.assert_not_called()
                        encoded = created.original_response.call_args.args[0]
                        decoded = wire_protocol.transform(base64.b64decode(encoded),
                                                          server.original_config[0]).decode()
                        self.assertEqual(json.loads(decoded.split("\n", 2)[2]), {})
                    self.assertEqual(database.player.starter_selection(server.db, payload["user_id"]), selection)
                    self.assertEqual(database.player.tutorial_character(server.db, payload["user_id"]), character_id)
                    stock = character_inventory.stock(
                        server.db, payload["user_id"], server.character_catalog)["stock_array"]
                    self.assertEqual([row["char_id"] for row in stock], [character_id])
                    source = server.character_catalog[character_id]["param"]
                    expected = dict(source)
                    for prefix in ("em_hp", "em_at", "em_re"):
                        rate = stock[0]["param"][prefix + "rate"]
                        gain = int(c_float(rate * (source["em_maxlv"] - 1)).value)
                        self.assertEqual(source[prefix + "mini"] + gain, source[prefix + "max"])
                        expected[prefix + "rate"] = rate
                    self.assertEqual(stock[0]["param"], expected)
                    self.assertEqual(server.character_catalog[character_id]["collection_no"],
                                     (1, 5, 9)[selection])
                    preview = self.signed_request(server, service.TUTORIAL_CHARACTER_PATH, {
                        **payload, "select_chara_no": selection})
                    preview.respond.assert_not_called()
                    encoded = preview.original_response.call_args.args[0]
                    decoded = wire_protocol.transform(base64.b64decode(encoded),
                                                      server.original_config[0]).decode()
                    team = json.loads(decoded.split("\n", 2)[2])
                    self.assertEqual(team["firstTeamList"], [0, 1, 2, 3, 4])
                    self.assertEqual([row["char_id"] for row in team["stockCharaList"]],
                                     [character_id, -1, -1, -1, -1])
                    for path, extra in (
                            (service.MY_PAGE_PATH, {}),
                            (service.CHARACTER_LIST_PATH, {"chara_id_list": "[32000,1,32000]"})):
                        result = self.signed_request(server, path, {**payload, **extra})
                        result.respond.assert_not_called()
                        encoded = result.original_response.call_args.args[0]
                        decoded = wire_protocol.transform(base64.b64decode(encoded),
                                                          server.original_config[0]).decode()
                        data = json.loads(decoded.split("\n", 2)[2])
                        if path == service.MY_PAGE_PATH:
                            self.assertEqual(data["user_status"]["chara_id"], character_id)
                        else:
                            model = server.character_catalog[character_id]["model_id"] - 1
                            self.assertEqual(data["modelIdList"], [model, 0, model])
                            self.assertEqual(data["nameList"][0], "チュート丸")
                            self.assertEqual(server.story_characters[32000]["model_id"], 1)
                    if selection == 0:
                        query = {**payload, "session_id": "private-session",
                                 "device_id": "private-device", "chara_id_list": "[3,1,2,3]"}
                        result = self.signed_request(server, service.CHARACTER_LIST_PATH, query)
                        result.respond.assert_not_called()
                        encoded = result.original_response.call_args.args[0]
                        decoded = wire_protocol.transform(base64.b64decode(encoded),
                                                          server.original_config[0]).decode()
                        rows = [server.character_catalog[item] for item in (3, 1, 2, 3)]
                        self.assertEqual(json.loads(decoded.split("\n", 2)[2]), {
                            "nameList": [row["name"] for row in rows],
                            "modelIdList": [2, 0, 1, 2],
                            "rarityList": [row["star_id"] for row in rows],
                        })
                        self.assertNotIn(32000, server.character_catalog)
                        for identifiers, expected in (
                                ([32000], {"nameList": ["チュート丸"], "modelIdList": [0],
                                           "rarityList": [0]}),
                                ([3, 32000, 1, 32000], {
                                    "nameList": [server.character_catalog[3]["name"], "チュート丸",
                                                 server.character_catalog[1]["name"], "チュート丸"],
                                    "modelIdList": [2, 0, 0, 0],
                                    "rarityList": [server.character_catalog[3]["star_id"], 0,
                                                   server.character_catalog[1]["star_id"], 0]})):
                            result = self.signed_request(server, service.CHARACTER_LIST_PATH, {
                                **query, "chara_id_list": json.dumps(identifiers)})
                            result.respond.assert_not_called()
                            encoded = result.original_response.call_args.args[0]
                            decoded = wire_protocol.transform(base64.b64decode(encoded),
                                                              server.original_config[0]).decode()
                            self.assertEqual(json.loads(decoded.split("\n", 2)[2]), expected)
                        collection = self.signed_request(server, service.CHARACTER_COLLECTION_PATH, query)
                        collection.respond.assert_not_called()
                        encoded = collection.original_response.call_args.args[0]
                        decoded = wire_protocol.transform(base64.b64decode(encoded),
                                                          server.original_config[0]).decode()
                        entries = json.loads(decoded.split("\n", 2)[2])["chara_array"]
                        self.assertEqual([entry["param"]["em_id"] for entry in entries], [character_id])
                        self.assertNotIn(32000, {entry["param"]["em_id"] for entry in entries})
                        self.assertEqual(character_inventory.count(server.db, payload["user_id"]), {"num": 1})
                        self.assertNotIn(2147483647, server.character_catalog)
                        with self.assertLogs(level="WARNING") as logs:
                            missing = self.signed_request(server, service.CHARACTER_LIST_PATH, {
                                **query, "chara_id_list": "[32000,2147483647,2]"})
                        missing.respond.assert_called_once_with(404, {"error": "character data unavailable"})
                        details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
                        self.assertEqual(details["reason_code"], "requested_character_id_not_in_catalog")
                        self.assertEqual(details["exception"]["type"], "LookupError")
                        self.assertEqual(details["exception"]["message"],
                                         "character catalog lookup unavailable: chara_id=2147483647")
                        self.assertNotIn("private-session", logs.output[0])
                        self.assertNotIn("private-device", logs.output[0])
                        self.assertNotIn("[32000,2147483647,2]", logs.output[0])
                        with self.assertLogs(level="WARNING") as logs:
                            missing = self.signed_request(server, service.CHARACTER_LIST_PATH, {
                                **query, "chara_id_list": "[-2147483648]"})
                        missing.respond.assert_called_once_with(404, {"error": "character data unavailable"})
                        details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
                        self.assertEqual(details["exception"]["message"],
                                         "character catalog lookup unavailable: chara_id=-2147483648")
                        self._assert_invalid_character_lists(server, query)
                        empty = self.signed_request(server, service.CHARACTER_LIST_PATH, {
                            **query, "chara_id_list": "[]"})
                        empty.respond.assert_not_called()
                        encoded = empty.original_response.call_args.args[0]
                        decoded = wire_protocol.transform(base64.b64decode(encoded),
                                                          server.original_config[0]).decode()
                        self.assertEqual(json.loads(decoded.split("\n", 2)[2]), {
                            "nameList": [], "modelIdList": [], "rarityList": []})
                        saved_catalog = server.character_catalog
                        server.character_catalog = None
                        with self.assertLogs(level="WARNING") as logs:
                            unavailable = self.signed_request(server, service.CHARACTER_LIST_PATH, query)
                        server.character_catalog = saved_catalog
                        unavailable.respond.assert_called_once_with(503, {
                            "error": "character catalog not configured"})
                        details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
                        self.assertEqual(details["reason_code"], "character_catalog_not_configured")
                        saved_catalog = server.character_catalog
                        server.character_catalog = {1: {"name": "incomplete"}}
                        with self.assertLogs(level="WARNING") as logs:
                            incomplete = self.signed_request(server, service.CHARACTER_LIST_PATH, {
                                **query, "chara_id_list": "[1]"})
                        server.character_catalog = saved_catalog
                        incomplete.respond.assert_called_once_with(404, {"error": "character data unavailable"})
                        details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
                        self.assertEqual(details["reason_code"],
                                         "character_catalog_response_field_missing_model_id")
                        self.assertEqual(details["exception"]["type"], "KeyError")
                    equipment = character_inventory.equip_data(
                        server.db, payload["user_id"], server.character_catalog)["equipData"]
                    self.assertEqual([row["char_id"] for row in equipment["tbl_list"][0]["charaList"]],
                                     [character_id, -1, -1, -1, -1])
                    story_payload = {**payload, "adv_part_id": 1, "area_id": -1}
                    invalid = self.signed_request(server, service.ADV_PART_PATH, story_payload, True)
                    invalid.respond.assert_called_once_with(400, {"error": "invalid request"})
                    for _ in range(2):
                        story = self.signed_request(server, service.ADV_PART_PATH, story_payload)
                        story.respond.assert_not_called()
                        encoded = story.original_response.call_args.args[0]
                        decoded = wire_protocol.transform(base64.b64decode(encoded),
                                                          server.original_config[0]).decode()
                        self.assertEqual(json.loads(decoded.split("\n", 2)[2]), {
                            "top_event_id": 1, "start_event_id": 1, "end_event_id": 2,
                            "home_event_id": 2, "area_id": -1, "advPartId": 1})
                    self.assertEqual(database.player.played_story_events(server.db, payload["user_id"]), [])
                    for event_type in (0, 1):
                        flag = {**payload, "adv_part_id": 1, "event_type": event_type}
                        invalid = self.signed_request(server, service.ADV_PLAY_FLAG_PATH, flag, True)
                        invalid.respond.assert_called_once_with(400, {"error": "invalid request"})
                        for _ in range(2):
                            played = self.signed_request(server, service.ADV_PLAY_FLAG_PATH, flag)
                            played.respond.assert_not_called()
                            encoded = played.original_response.call_args.args[0]
                            decoded = wire_protocol.transform(base64.b64decode(encoded),
                                                              server.original_config[0]).decode()
                            self.assertEqual(decoded.split("\n", 2)[2], "")
                    self.assertEqual(sorted(database.player.played_story_events(server.db, payload["user_id"])),
                                     [(1, 0), (1, 1)])
                    for adv_part_id, event_type, status in ((9, 1, 404), (1, 4, 404), (1, True, 400)):
                        rejected = self.signed_request(server, service.ADV_PLAY_FLAG_PATH, {
                            **payload, "adv_part_id": adv_part_id, "event_type": event_type})
                        self.assertEqual(rejected.respond.call_args.args[0], status)
                    battle = service.tutorial_battle(server.db, {**payload, "cam_mode": False},
                                                     server.character_catalog)
                    self.assertEqual(battle["friendChara"]["char_id"], character_id)
                    replay = service.tutorial_replay(
                        {**payload, "select_chara_no": (selection + 1) % 3},
                        server.character_catalog, server.tutorial_definitions, db=server.db)
                    self.assertEqual(replay["firstTeamList"], [0, 1, 2, 3, 4])
                    self.assertEqual(replay["stockCharaList"][0]["char_id"], starter_ids[(selection + 1) % 3])
                    self.assertEqual(database.player.tutorial_character(server.db, payload["user_id"]), character_id)
                    conflict = self.signed_request(
                        server, service.SAVE_CREATE_PATH, {**payload, "character_id": (selection + 1) % 3})
                    conflict.respond.assert_called_once_with(409, {"error": "character inventory conflict"})
                    self.assertEqual(database.player.starter_selection(server.db, payload["user_id"]), selection)
                    if selection == 0:
                        progress = self.signed_request(server, service.TUTORIAL_PROGRESS_UPDATE_PATH, {
                            **payload, "progress": service.TUTORIAL_CLEAR})
                        self.assertEqual(progress.respond.call_args.args[0], 400)
                        self.assertEqual(database.player.starter_selection(server.db, payload["user_id"]), selection)
                    result = self.signed_request(server, "/~app03/v63000/request_battle_clr.php", {
                        **payload, "btlclr_json": '{"area_id":1}', "b_survival": 2, "b_sugoroku": 0,
                        "sugoroku_id": 0, "puzzle_mission_clear_num": 0, "medal_boost_rate": 1.0})
                    result.respond.assert_not_called()
                    end = self.signed_request(server, service.ADV_PLAY_FLAG_PATH, {
                        **payload, "adv_part_id": 1, "event_type": 2})
                    end.respond.assert_not_called()
                    for _ in range(2):
                        cleared = self.signed_request(server, service.TUTORIAL_CLEAR_PATH, payload)
                        cleared.respond.assert_not_called()
                    self.assertEqual(database.player.starter_selection(server.db, payload["user_id"]), selection)
                    self.assertFalse(database.player.tutorial_pending(server.db, payload["user_id"]))
                    self.assertTrue(database.player.is_tutorial_complete(server.db, payload["user_id"]))
                    retry = self.signed_request(server, service.SAVE_CREATE_PATH, payload)
                    retry.respond.assert_not_called()
                    self.assertEqual(database.player.starter_selection(server.db, payload["user_id"]), selection)
                    after_battle = self.signed_request(server, service.ADV_PART_PATH, story_payload)
                    after_battle.respond.assert_not_called()
                    encoded = after_battle.original_response.call_args.args[0]
                    decoded = wire_protocol.transform(base64.b64decode(encoded),
                                                      server.original_config[0]).decode()
                    self.assertEqual(json.loads(decoded.split("\n", 2)[2]), {
                        "top_event_id": 1, "start_event_id": 1, "end_event_id": 2,
                        "home_event_id": 2, "area_id": -1, "advPartId": 1})
                    for event_type in range(4):
                        for _ in range(2):
                            played = self.signed_request(server, service.ADV_PLAY_FLAG_PATH, {
                                **payload, "adv_part_id": 1, "event_type": event_type})
                            played.respond.assert_not_called()
                    self.assertEqual(sorted(database.player.played_story_events(server.db, payload["user_id"])),
                                     [(1, event_type) for event_type in range(4)])
                home_payload = {"user_id": "000", "session_id": "private-session",
                                "device_id": "private-device", "vc": "63000"}

                def read_home():
                    handler = self.signed_request(server, service.HOME_PARAM_PATH, home_payload)
                    handler.respond.assert_not_called()
                    encoded = handler.original_response.call_args.args[0]
                    decoded = wire_protocol.transform(base64.b64decode(encoded),
                                                      server.original_config[0]).decode()
                    return json.loads(decoded.split("\n", 2)[2])

                menu = read_home()
                self.assertEqual(menu["name"], "Player")
                for field in ("msn", "neko", "bgno", "fpno", "reduced_flag",
                              "gauge_red_white_limit", "gauge_red_limit", "gauge_orange_limit",
                              "gauge_yellow_limit", "gauge_white_limit", "gauge_black_limit"):
                    self.assertIs(type(menu[field]), int)
                self.assertIsInstance(menu["dscr"], list)
                self.assertIsInstance(menu["btn"], list)
                self.assertTrue(all(type(item["iNo"]) is int and isinstance(item["szLable"], str)
                                    for item in menu["btn"]))
                self.assertGreaterEqual(len(menu["pp"]), 5)
                self.assertTrue(all(type(item["iImageNo"]) is int and type(item["iAttribute"]) is int
                                    for item in menu["pp"]))
                with database.commander.commander_transaction(server.db) as transaction:
                    old = transaction.home_settings("000")
                    transaction.update_home_settings("000", None, old[1], old[2], old[3])
                for _ in range(2):
                    for path in (service.TOKEN_CREDENTIAL_PATH, service.SAVE_CHECK_PATH,
                                 service.TITLE_PARAM_PATH):
                        login = self.signed_request(server, path, {**home_payload, "verifier": ""})
                        login.respond.assert_not_called()
                with database.commander.commander_transaction(server.db) as transaction:
                    self.assertIsNone(transaction.home_settings("000")[0])
                self.assertEqual(read_home()["name"], "Player")
                with database.commander.commander_transaction(server.db) as transaction:
                    self.assertEqual(transaction.home_settings("000"), ("Player", *old[1:]))
                for paths in ((service.HOME_PARAM_PATH, service.HOME_PARAM_PATH),
                              (service.UPDATE_DISPLAY_NAME_PATH, service.HOME_PARAM_PATH),
                              (service.HOME_PARAM_PATH, service.UPDATE_DISPLAY_NAME_PATH)):
                    with self.subTest(paths=paths):
                        with database.commander.commander_transaction(server.db) as transaction:
                            transaction.update_home_settings("000", None, old[1], old[2], old[3])
                        with ThreadPoolExecutor(max_workers=2) as executor:
                            requests = list(executor.map(
                                lambda path: self.signed_request(server, path, home_payload), paths))
                        self._assert_home_responses(server, paths, requests)
                        with database.commander.commander_transaction(server.db) as transaction:
                            self.assertEqual(transaction.home_settings("000"), ("Player", *old[1:]))
                late = self.signed_request(server, service.UPDATE_DISPLAY_NAME_PATH, home_payload)
                late.respond.assert_not_called()
                with database.commander.commander_transaction(server.db) as transaction:
                    transaction.update_home_settings("000", "Existing name", old[1], old[2], old[3])
                for _ in range(2):
                    self.signed_request(server, service.UPDATE_DISPLAY_NAME_PATH,
                                        home_payload).respond.assert_not_called()
                self.assertEqual(read_home()["name"], "Existing name")
                with database.commander.commander_transaction(server.db) as transaction:
                    self.assertEqual(transaction.home_settings("000"), ("Existing name", *old[1:]))
                database.player.create_save(server.db, "home-no-settings", 1)
                no_settings = {**home_payload, "user_id": "home-no-settings"}
                for path in (service.HOME_PARAM_PATH, service.UPDATE_DISPLAY_NAME_PATH):
                    with self.assertLogs(level="WARNING") as logs:
                        rejected = self.signed_request(server, path, no_settings)
                    self.assertEqual(rejected.respond.call_args.args[0], 409)
                    details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
                    self.assertEqual(details["reason_code"], "home_settings_missing")
                with database.commander.commander_transaction(server.db) as transaction:
                    self.assertIsNone(transaction.home_settings("home-no-settings"))
                no_save_payload = {**home_payload, "user_id": "home-no-save"}
                updated_name = self.signed_request(
                    server, service.UPDATE_DISPLAY_NAME_PATH, no_save_payload)
                updated_name.respond.assert_not_called()
                encoded = updated_name.original_response.call_args.args[0]
                decoded = wire_protocol.transform(base64.b64decode(encoded),
                                                  server.original_config[0]).decode()
                self.assertEqual(decoded.split("\n", 2)[2], "")
                with database.commander.commander_transaction(server.db) as transaction:
                    self.assertEqual(transaction.account_display_name("home-no-save"), "Player")
                with self.assertLogs(level="WARNING") as logs:
                    no_save = self.signed_request(
                        server, service.HOME_PARAM_PATH, no_save_payload)
                no_save.respond.assert_called_once_with(409, {"error": "save unavailable"})
                details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
                self.assertEqual(details["reason_code"], "save_missing_or_tutorial_state_unsupported")
                self.assertNotIn("private-session", logs.output[0])
                self.assertFalse(database.player.save_exists(server.db, "home-no-save"))
                self.signed_request(server, service.SAVE_CREATE_PATH, {
                    **home_payload, "user_id": "home-no-save", "character_id": 0,
                    "inviteCode": ""}).respond.assert_not_called()
                self.signed_request(server, service.HOME_PARAM_PATH, {
                    **home_payload, "user_id": "home-no-save"}).respond.assert_not_called()
                rollback = {"user_id": "rollback", "session_id": "test", "device_id": "test",
                            "character_id": 0, "inviteCode": ""}
                with mock.patch.object(database.character.CharacterInventoryTransaction, "create_wallet",
                                       side_effect=StorageConflict("private-rollback")):
                    failed = self.signed_request(server, service.SAVE_CREATE_PATH, rollback)
                failed.respond.assert_called_once_with(500, {"error": "service unavailable"})
                self.assertFalse(database.player.save_exists(server.db, "rollback"))
                self.assertIsNone(database.player.starter_selection(server.db, "rollback"))
                self.signed_request(server, service.SAVE_CREATE_PATH, rollback).respond.assert_not_called()
                self.assertEqual(database.player.starter_selection(server.db, "rollback"), 0)
                concurrent = {**rollback, "user_id": "concurrent"}
                with ThreadPoolExecutor(max_workers=2) as executor:
                    requests = list(executor.map(
                        lambda value: self.signed_request(server, service.SAVE_CREATE_PATH, {
                            **concurrent, "character_id": value}), (0, 1)))
                self.assertEqual(sum(not request.respond.called for request in requests), 1)
                chosen = database.player.starter_selection(server.db, "concurrent")
                self.assertIn(chosen, (0, 1))
                self.assertEqual(database.player.tutorial_character(server.db, "concurrent"), starter_ids[chosen])
                for selection in (True, -1, 3):
                    rejected = self.signed_request(server, service.SAVE_CREATE_PATH, {
                        "user_id": "invalid", "character_id": selection, "inviteCode": ""})
                    rejected.respond.assert_called_once_with(400, {"error": "invalid request"})
                    self.assertFalse(database.player.save_exists(server.db, "invalid"))
                self.assertEqual(database.player.played_story_events(server.db, "missing"), [])
                missing_save = self.signed_request(server, service.ADV_PLAY_FLAG_PATH, {
                    "user_id": "missing", "session_id": "test", "device_id": "test",
                    "adv_part_id": 1, "event_type": 1})
                missing_save.respond.assert_called_once_with(409, {"error": "save unavailable"})
                database.player.create_save(server.db, "legacy", 1)
                self.assertIsNone(database.player.starter_selection(server.db, "legacy"))
                with self.assertLogs(level="WARNING") as logs:
                    legacy = self.signed_request(server, service.ADV_PART_PATH, {
                        "user_id": "legacy", "session_id": "private-session", "device_id": "private-device",
                        "adv_part_id": 1, "area_id": -1})
                legacy.respond.assert_called_once_with(
                    503, {"error": "character or tutorial definition unavailable"})
                diagnostic = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
                self.assertEqual(diagnostic["exception"]["message"],
                                 "persisted tutorial starter selection unavailable")
                self.assertEqual((diagnostic["adv_part_id"], diagnostic["area_id"]), (1, -1))
                for adv_part_id, area_id in ((9, 7), (1, 1), (1, 2 ** 80)):
                    with self.assertLogs(level="WARNING") as logs:
                        missing = self.signed_request(server, service.ADV_PART_PATH, {
                            "user_id": "000", "session_id": "private-session", "device_id": "private-device",
                            "adv_part_id": adv_part_id, "area_id": area_id})
                    missing.respond.assert_called_once_with(
                        503, {"error": "tutorial story mapping unavailable"})
                    self.assertEqual(len(logs.records), 1)
                    details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
                    self.assertEqual((details["selection"], details["adv_part_id"], details["area_id"]),
                                     (0, adv_part_id, area_id))
                    self.assertEqual(details["exception"]["type"], "StoryUnavailable")
                for adv_part_id, event_type, reason in (
                        (9, 1, "story_adv_part_mapping_missing"),
                        (1, 4, "story_event_type_not_supported")):
                    with self.assertLogs(level="WARNING") as logs:
                        rejected = self.signed_request(server, service.ADV_PLAY_FLAG_PATH, {
                            "user_id": "000", "session_id": "private-session", "device_id": "private-device",
                            "adv_part_id": adv_part_id, "event_type": event_type})
                    rejected.respond.assert_called_once_with(404, {"error": "not found"})
                    diagnostic = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
                    self.assertEqual(diagnostic["reason_code"], reason)
                    self.assertEqual((diagnostic["adv_part_id"], diagnostic["event_type"]),
                                     (adv_part_id, event_type))
                    self.assertNotIn("private-session", logs.output[0])

            with (mock.patch.object(account_server, "signed_protocol_address", return_value=True),
                  mock.patch.object(account_server.ThreadingHTTPServer, "__init__", return_value=None),
                  mock.patch.object(tutorial_fixture, "build_tutorial_story",
                                    side_effect=AssertionError("story fixture must not run")),
                  mock.patch.object(account_server.AccountServer, "serve_forever", autospec=True,
                                    side_effect=exercise) as serve,
                  mock.patch.object(account_server.AccountServer, "server_close")):
                run_isolated(runtime)
            serve.assert_called_once()

    def test_default_mapping_requires_its_referenced_characters(self):
        with tempfile.TemporaryDirectory() as directory:
            with (mock.patch.object(account_server, "AccountServer") as create,
                  mock.patch.object(server_main.service, "load_character_catalog",
                                    return_value={1: {"param": {}}})):
                with self.assertRaisesRegex(ValueError, "invalid tutorial selection mapping"):
                    run_isolated(directory)
            create.assert_not_called()

    @mock.patch("game.signed_dispatch.OPEN_PATHS", service.IMPLEMENTED_POST_PATHS)
    def test_isolated_story_diagnostics_distinguish_missing_selection_mapping_and_invalid_fields(self):
        server = SimpleNamespace(db=seed_db(), original_config=(b"cipher", b"signature", 63000),
                                 tutorial_definitions={})
        payload = {"user_id": "private-user", "session_id": "private-session",
                   "device_id": "private-device", "adv_part_id": 1, "area_id": -1}
        cases = (
            (None, payload, 503, "persisted tutorial starter selection unavailable"),
            (2, payload, 503, "tutorial selection mapping unavailable: selection=2"),
            (2, {**payload, "area_id": "private-area"}, 400, "area_id must be an integer"),
        )
        for selection, request, status, message in cases:
            with self.subTest(message=message):
                with (mock.patch.object(service, "supported_character", return_value=3),
                      mock.patch.object(database.player, "starter_selection", return_value=selection),
                      self.assertLogs(level="WARNING") as logs):
                    handler = self.signed_request(server, service.ADV_PART_PATH, request)
                self.assertEqual(handler.respond.call_args.args[0], status)
                self.assertEqual(len(logs.records), 1)
                details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
                self.assertEqual(details["exception"]["message"], message)
                self.assertEqual(details["adv_part_id"], 1)
                self.assertNotIn("private-", logs.output[0])
                self.assertNotIn("cipher", logs.output[0])
                self.assertNotIn("signature", logs.output[0])

        with (mock.patch.object(service, "supported_character", return_value=None),
              self.assertLogs(level="WARNING") as logs):
            handler = self.signed_request(server, service.ADV_PART_PATH, payload)
        handler.respond.assert_called_once_with(409, {"error": "tutorial state unavailable"})
        details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
        self.assertEqual(details["reason_code"], "save_missing_or_tutorial_state_unsupported")
        self.assertEqual((details["adv_part_id"], details["area_id"]), (1, -1))
        self.assertNotIn("private-", logs.output[0])

        with (mock.patch.object(service, "supported_character",
                                side_effect=StorageError("private-sql-parameters")),
              self.assertLogs(level="WARNING") as logs):
            handler = self.signed_request(server, service.ADV_PART_PATH, payload)
        handler.respond.assert_called_once_with(500, {"error": "service unavailable"})
        details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
        self.assertEqual(details["exception"]["type"], "StorageError")
        self.assertNotIn("private-sql-parameters", logs.output[0])


    def test_startup_logs_only_addresses_after_listener_ready_without_services(self):
        initializers = (
            (account_server.database.player, "initialize_saves"),
            (account_server.gacha, "initialize"),
        )
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            runtime = Path(directory)
            (runtime / "resource" / "UI").mkdir(parents=True)
            (runtime / "resource" / "UI" / "sample.assetbundle").write_bytes(b"resource")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            seed_calls = [stack.enter_context(mock.patch.object(module, name))
                          for module, name in initializers]
            stack.enter_context(mock.patch.object(account_server.ThreadingHTTPServer, "__init__",
                                                 return_value=None))
            serve = stack.enter_context(mock.patch.object(account_server.AccountServer, "serve_forever"))
            stack.enter_context(mock.patch.object(account_server.AccountServer, "server_close"))
            resources = stack.enter_context(mock.patch.object(
                server_main, "load_runtime_catalog", wraps=server_main.load_runtime_catalog))
            characters = stack.enter_context(mock.patch.object(
                service, "load_character_catalog", return_value=self.characters))
            tutorials = stack.enter_context(mock.patch.object(
                server_main.tutorial_catalog, "load", wraps=server_main.tutorial_catalog.load))
            gifts = stack.enter_context(mock.patch.object(
                server_main.story_gifts, "load_catalog", wraps=server_main.story_gifts.load_catalog))
            with self.assertLogs(level="INFO") as logs:
                run_isolated(runtime)
            self.assertEqual([record.getMessage() for record in logs.records], [
                "管理后台: http://127.0.0.1:53184/admin/",
                "服务器接入地址: http://127.0.0.1:53184",
            ])
            resources.assert_called_once()
            characters.assert_called_once()
            tutorials.assert_called_once()
            gifts.assert_called_once()
            for initialize in seed_calls:
                initialize.assert_called_once_with(
                    test_db(runtime))
            serve.assert_called_once()

    def test_failed_definition_load_does_not_log_addresses(self):
        with tempfile.TemporaryDirectory() as directory:
            with (mock.patch.object(account_server, "AccountServer") as create,
                  mock.patch.object(service, "load_character_catalog",
                                    side_effect=ValueError("invalid test catalog")),
                  self.assertNoLogs(level="INFO")):
                with self.assertRaisesRegex(ValueError, "invalid test catalog"):
                    run_isolated(directory)
            create.assert_not_called()

    def test_listener_failure_does_not_log_addresses_and_preserves_reason(self):
        with tempfile.TemporaryDirectory() as directory:
            with (mock.patch.object(account_server, "AccountServer",
                                    side_effect=OSError("port bind failed")),
                  self.assertNoLogs(level="INFO")):
                with self.assertRaisesRegex(OSError, "port bind failed"):
                    run_isolated(directory)

    def test_launcher_creates_database_without_external_resource_or_key_files(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / "runtime"
            with (mock.patch.object(account_server.AccountServer, "serve_forever"),
                  mock.patch.object(server_main.logging, "basicConfig")):
                run_isolated(runtime)
            db = test_db(runtime)
            db.mysql.verify()
            import database
            database.player.create_save(db, "signed-user", 42)
            self.assertTrue(database.player.save_exists(db, "signed-user"))
            self.assertFalse((runtime / "original-cipher.key").exists())
            self.assertFalse((runtime / "original-signature.key").exists())

    def test_partial_original_protocol_key_pair_fails_and_preserves_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            key = runtime / "original-cipher.key"
            key.write_bytes(b"existing key material")
            with self.assertRaisesRegex(FileNotFoundError, "both original protocol key files"):
                run_isolated(runtime)
            self.assertEqual(key.read_bytes(), b"existing key material")

    def test_protocol_keys_are_loaded_from_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "original-cipher.key").write_bytes(b"cipher")
            (runtime / "original-signature.key").write_bytes(b"signature")
            with mock.patch.object(account_server, "AccountServer") as create:
                run_isolated(runtime)
            self.assertEqual(create.call_args.kwargs["original_config"], (b"cipher", b"signature", 63000))
            (runtime / "original-cipher.key").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "must not be empty"):
                run_isolated(runtime)

    def test_partial_resource_catalog_configuration_fails_clearly(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "resource").mkdir()
            with self.assertRaisesRegex(FileNotFoundError, "both asset lists"):
                run_isolated(runtime)

    def test_private_diagnostics_file_is_passed_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            private = runtime / "private"
            private.mkdir()
            (private / "enable-diagnostics").touch()
            with self.assertRaisesRegex(FileNotFoundError, "诊断日志文件不存在"):
                run_isolated(runtime)
            diagnostic = private / "requests.jsonl"
            diagnostic.touch()
            user_file = private / "collection-test-user.txt"
            user_file.write_text("test-user", encoding="utf-8")
            with mock.patch.object(account_server, "AccountServer") as create:
                run_isolated(runtime)
            self.assertEqual(create.call_args.kwargs["diagnostic_path"], diagnostic)
            self.assertNotIn("collection_user_path", create.call_args.kwargs)

    def test_explicit_private_files_are_validated_and_loaded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            diagnostic = root / "requests.jsonl"
            diagnostic.touch()
            with (mock.patch.object(account_server, "signed_protocol_address", return_value=True),
                  mock.patch.object(account_server.ThreadingHTTPServer, "__init__", return_value=None)):
                server = account_server.AccountServer(("127.0.0.1", 53184), test_db(root),
                                           signed_protocol_enabled=True, diagnostic_path=diagnostic)
                self.assertIsNotNone(server.diagnostic_stream)
                server.diagnostic_stream.close()
                with self.assertRaisesRegex(ValueError, "diagnostic log requires"):
                    account_server.AccountServer(("127.0.0.1", 53184), test_db(root),
                                      signed_protocol_enabled=True, diagnostic_path="relative.log")

    def test_access_matches_configured_authority_only(self):
        handler = object.__new__(server_main.ServerHandler)
        handler.server = SimpleNamespace(game_endpoint=endpoint(9123))
        handler.client_address = ("127.0.0.1", 1234)
        handler.headers = Message()
        handler.headers["Host"] = "127.0.0.1:9123"
        self.assertIsNone(handler.game_access())
        handler.headers.replace_header("Host", "127.0.0.1:53164")
        self.assertEqual(handler.game_access(), 400)
        handler.headers["Origin"] = "https://example.invalid"
        self.assertEqual(handler.game_access(), 403)


class StartupDatabaseProtectionTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.object(account_server.ThreadingHTTPServer, "__init__",
                                             return_value=None))
        stack.enter_context(mock.patch.object(account_server.AccountServer, "serve_forever"))
        stack.enter_context(mock.patch.object(account_server.AccountServer, "server_close"))
        stack.enter_context(mock.patch.object(server_main.logging, "basicConfig"))
        stack.enter_context(mock.patch.object(logging.getLogger(), "addHandler"))

    def test_one_listener_serves_both_roles(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(account_server, "AccountServer") as create:
            run_isolated(directory, port=8001)
            server = create.return_value
            self.assertEqual(create.call_args.args[0], ("127.0.0.1", 8001))
            self.assertEqual(server.trusted_proxies, ("127.0.0.1",))
            self.assertEqual(server.game_endpoint, endpoint(8001))

    def test_restart_preserves_save_and_admin_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            run_isolated(directory)
            db = test_db(directory)
            database.player.create_save(db, "restart", 1)
            story = server_main.service.load_story_character(db)[32000]
            story["name"] = "Edited story character"
            definition_database.save_story_character(db, story)
            run_isolated(directory)
            self.assertTrue(database.player.save_exists(db, "restart"))
            self.assertEqual(server_main.service.load_story_character(db)[32000], story)
