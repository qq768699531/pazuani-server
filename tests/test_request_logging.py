import json
import io
import unittest
from email.message import Message
from types import SimpleNamespace
from unittest import mock

from web import account_handler
from web import account_server
from resources.resource_catalog import ResourceCatalog
from web.resource_handler import ResourceHandler


class RequestLoggingTests(unittest.TestCase):
    def test_favicon_has_no_content_or_warning_and_other_paths_still_log(self):
        handler = object.__new__(ResourceHandler)
        handler.server = SimpleNamespace(resource_catalog=ResourceCatalog())
        handler.send_response = mock.Mock()
        handler.send_header = mock.Mock()
        handler.end_headers = mock.Mock()
        handler.wfile = io.BytesIO()
        for path in ("/favicon.ico", "/favicon.ico?v=1"):
            handler.request_handler = "unmatched"
            handler.path = path
            handler.send_response.reset_mock()
            handler.end_headers.reset_mock()
            with self.assertNoLogs(level="WARNING"):
                handler.do_GET()
            handler.send_response.assert_called_once_with(204)
            handler.end_headers.assert_called_once_with()
            self.assertEqual(handler.request_handler, "favicon")
            self.assertEqual(handler.wfile.getvalue(), b"")

        handler.path = "/favicon.ico.bak"
        handler.request_handler = "unmatched"
        handler.send_response.reset_mock()
        with self.assertLogs(level="WARNING") as logs:
            handler.do_GET()
        handler.send_response.assert_called_once_with(404)
        self.assertIn("get_route_not_implemented", logs.output[0])

    def test_unmatched_error_retains_actual_path_without_query_or_fragment(self):
        handler = object.__new__(account_handler.AccountHandler)
        handler.server = SimpleNamespace()
        handler.request_handler = "unmatched"
        for path in ("/unknown/path", "/\\~app03/AssetBundles/v63000/Android/UI/S_No_301919.assetbundle",
                     "/line\r\nbreak\t%0A"):
            handler.path = path + "?token=private-query#private-fragment"
            with self.subTest(path=path), self.assertLogs(level="WARNING") as logs:
                handler.log_error_detail(404)
            details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
            self.assertEqual(details["path"], path)
            self.assertEqual(details["handler"], "unmatched")
            self.assertNotIn("private", logs.output[0])
            self.assertNotIn("\n", logs.output[0])

    def test_resource_query_rejection_identifies_reason_without_query_value(self):
        target = "/~app03/AssetBundles/v63000/Android/Event/example.assetbundle"
        handler = object.__new__(ResourceHandler)
        handler.server = SimpleNamespace(
            resource_catalog=SimpleNamespace(files={target: object()}, manifests={}))
        handler.path = target + "?token=private-query"
        handler.request_handler = "unmatched"
        handler.send_response = mock.Mock()
        handler.send_header = mock.Mock()
        handler.end_headers = mock.Mock()
        handler.wfile = io.BytesIO()
        with self.assertLogs(level="WARNING") as logs:
            handler.do_GET()
        handler.send_response.assert_called_once_with(400)
        details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
        self.assertEqual((details["handler"], details["reason_code"]),
                         ("resource", "resource_query_not_allowed"))
        self.assertNotIn("private-query", logs.output[0])

    def test_bad_form_logs_specific_header_constraint_without_request_values(self):
        handler = object.__new__(account_handler.AccountHandler)
        handler.path = account_handler.service.ADV_PART_PATH
        handler.request_handler = "signed_protocol"
        handler.server = SimpleNamespace()
        handler.headers = Message()
        handler.headers["Content-Length"] = "4"
        handler.headers["Content-Type"] = "private-content-type"
        handler.request_body = b"body"
        handler.signed_protocol_available = mock.Mock(return_value=True)
        handler.send_response = mock.Mock()
        handler.send_header = mock.Mock()
        handler.end_headers = mock.Mock()
        handler.wfile = io.BytesIO()
        with self.assertLogs(level="WARNING") as logs:
            handler.signed_protocol_post()
        handler.send_response.assert_called_once_with(400)
        details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
        self.assertEqual(details["exception"]["message"],
                         "Content-Type must be application/x-www-form-urlencoded")
        self.assertNotIn("private-content-type", logs.output[0])

    def test_unexpected_error_is_logged_once_and_still_propagates(self):
        handler = object.__new__(account_handler.AccountHandler)
        handler.server = SimpleNamespace()
        error = RuntimeError("private-error-marker")
        with (mock.patch.object(account_handler.BaseHTTPRequestHandler, "handle_one_request", side_effect=error),
              self.assertLogs(level="WARNING") as logs):
            try:
                handler.handle_one_request()
            except RuntimeError as caught:
                self.assertIs(caught, error)
                account_server.AccountServer.handle_error(None, None, None)
            else:
                self.fail("unexpected exception was swallowed")
        self.assertEqual(len(logs.records), 1)
        details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
        self.assertEqual(details["exception"]["type"], "RuntimeError")
        self.assertTrue(details["exception"]["frames"])
        self.assertNotIn("private-error-marker", logs.output[0])

    def test_preserves_complete_targets_without_starting_server(self):
        resource = "/~app03/AssetBundles/v63000/Android/Message/example.bin"
        targets = (
            (resource + "?version=1", "resource", 200),
            (resource + ".missing?version=2", "unmatched", 404),
            ("/unknown/path?first=one&second=two", "unmatched", 404),
            ("/unknown/" + "a" * 32 + "/result?mode=1", "unmatched", 409),
            ("/line\r\nbreak\t%0A?value=one\nnext#fragment", "unmatched", 404),
            ("/" + "a" * 3000 + "?value=end", "unmatched", 404),
        )
        handler = object.__new__(account_handler.AccountHandler)
        handler.command = "GET"
        handler.server = SimpleNamespace(
            resource_catalog=SimpleNamespace(files={resource: object()}, manifests={}),
            diagnostic_stream=None)
        for target, expected_handler, status in targets:
            with self.subTest(status=status, handler=expected_handler):
                handler.path = target
                handler.request_handler = "unmatched"
                with self.assertLogs(level="INFO") as logs:
                    handler.log_request(status)
                self.assertEqual(len(logs.output), 1)
                line = logs.output[0]
                logged_target, metadata = line.split(" path=", 1)[1].rsplit(" status=", 1)
                self.assertEqual(json.loads(logged_target), target)
                self.assertEqual(metadata, f"{status} handler={expected_handler}")
                self.assertIn("method=GET", line)
                self.assertRegex(line, r"time=\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00")
                self.assertNotIn("\n", line)
                self.assertNotIn("\r", line)

    def test_does_not_add_headers_or_body(self):
        handler = object.__new__(account_handler.AccountHandler)
        handler.command = "POST"
        handler.path = "/~app03/v63000/request_mypage.php?mode=1"
        handler.request_handler = "signed_protocol"
        handler.headers = {"Authorization": "example-header-marker"}
        handler.request_body = b"example-body-marker"
        with self.assertLogs(level="INFO") as logs:
            handler.log_request(409)
        self.assertIn(json.dumps(handler.path), logs.output[0])
        self.assertIn("status=409 handler=signed_protocol", logs.output[0])
        self.assertNotIn("example-header-marker", logs.output[0])
        self.assertNotIn("example-body-marker", logs.output[0])
