import base64
import json
import os
import tempfile
import unittest
from email.message import Message
from types import SimpleNamespace
from urllib.parse import urlencode
from unittest import mock

from game import account_handler
from game import account_server
import database
import database.player
from game import service
from game import wire_protocol


class SignedUserIdentityTests(unittest.TestCase):
    def test_signed_user_id_is_the_save_key_without_device_mapping(self):
        with tempfile.TemporaryDirectory() as directory:
            db = os.path.join(directory, "test.sqlite")
            database.player.initialize_saves(db)
            database.player.create_save(db, "alice", 42)
            database.player.create_save(db, "001", 42)
            handler = object.__new__(account_handler.AccountHandler)
            cipher, signature = b"cipher", b"signature"
            handler.server = SimpleNamespace(
                db=db, original_config=(cipher, signature, 63000),
                character_catalog=None, tutorial_definitions=None)
            handler.path = service.SAVE_CHECK_PATH
            handler.signed_protocol_available = mock.Mock(return_value=True)
            handler.receive_body = mock.Mock()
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
                handler.do_POST()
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

    def test_signed_initialization_creates_usable_save(self):
        with tempfile.TemporaryDirectory() as directory:
            db = os.path.join(directory, "test.sqlite")
            with (mock.patch.object(account_server, "signed_protocol_address", return_value=True),
                  mock.patch.object(account_server.ThreadingHTTPServer, "__init__", return_value=None)):
                account_server.AccountServer(("127.0.0.1", 53164), db, signed_protocol_enabled=True)
            database.player.create_save(db, "signed-user", 42)
            self.assertTrue(database.player.save_exists(db, "signed-user"))
