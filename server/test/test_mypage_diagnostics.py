import unittest
from email.message import Message
from types import SimpleNamespace
from unittest import mock

import app
import character_inventory
import home_state
import recovery
import service


class MyPageDiagnosticsTests(unittest.TestCase):
    def request(self, *, character=41, save_exists=True, error=None):
        handler = object.__new__(app.AccountHandler)
        handler.path = service.MY_PAGE_PATH
        handler.headers = Message()
        handler.headers["Content-Length"] = "4"
        handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
        handler.request_body = b"body"
        handler.server = SimpleNamespace(db=mock.sentinel.db, original_config=(None, None, None))
        handler.signed_protocol_available = mock.Mock(return_value=True)
        handler.respond = mock.Mock()
        payload = {"user_id": "example-user", "session_id": "example-session", "device_id": "example-device"}
        with (mock.patch.object(app.wire_protocol, "decode_signed_form", return_value=payload),
              mock.patch.object(service, "supported_character", return_value=character),
              mock.patch.object(app.database, "save_exists", return_value=save_exists),
              mock.patch.object(home_state, "mypage", side_effect=error, return_value=None)):
            with self.assertLogs(level="WARNING") as logs:
                handler.signed_protocol_post()
        for line in logs.output:
            for value in payload.values():
                self.assertNotIn(value, line)
            self.assertNotIn("private-error-marker", line)
        return handler, logs.output

    def test_missing_save_and_unsupported_tutorial_have_distinct_reasons(self):
        for exists, reason in ((False, "save_missing"), (True, "tutorial_state_unsupported")):
            handler, logs = self.request(character=None, save_exists=exists)
            handler.respond.assert_called_once_with(409, {"error": "tutorial state unavailable"})
            self.assertIn("MY_PAGE unavailable reason=" + reason, logs[0])

    def test_persisted_state_conflicts_log_only_reason_codes(self):
        cases = (
            (home_state.HomeUnavailable("commander_progress_requires_migration"),
             "commander_progress_requires_migration"),
            (home_state.HomeUnavailable("wallet_missing"), "wallet_missing"),
            (home_state.HomeUnavailable("recovery_state_requires_migration"),
             "recovery_state_requires_migration"),
            (character_inventory.FormationUnavailable(
                "formation_inventory_reference_missing", "private-error-marker"),
             "formation_inventory_reference_missing"),
            (recovery.RecoveryConflict("private-error-marker", reason="recovery_policy_mismatch"),
             "recovery_policy_mismatch"),
            (recovery.RecoveryConflict("private-error-marker", reason="recovery_clock_invalid"),
             "recovery_clock_invalid"),
            (LookupError("private-error-marker"), "home_data_unavailable"),
        )
        for error, reason in cases:
            with self.subTest(reason=reason):
                handler, logs = self.request(error=error)
                handler.respond.assert_called_once_with(
                    409, {"error": "persisted home state unavailable"})
                self.assertEqual(len(logs), 1)
                self.assertTrue(logs[0].endswith("MY_PAGE unavailable reason=" + reason))

    def test_range_and_disappearing_save_are_diagnosable_without_values(self):
        handler, logs = self.request(error=OverflowError("private-error-marker"))
        handler.respond.assert_called_once_with(409, {"error": "home state exceeds client range"})
        self.assertIn("reason=client_integer_range_exceeded", logs[0])
        handler, logs = self.request()
        handler.respond.assert_called_once_with(409, {"error": "save unavailable"})
        self.assertIn("reason=save_unavailable", logs[0])
