import json
import io
import unittest
from tests.mysql_instance import seed_db
from email.message import Message
from types import SimpleNamespace
from unittest import mock

from game import account_handler
from game import account_server
from game import character_inventory
from game import home_state
from game import numeric_rules
from game import recovery
from game import service
from . import test_character_inventory as inventory_tests


class MyPageDiagnosticsTests(unittest.TestCase):
    def request(self, *, character=41, save_exists=True, error=None, result=None, expect_warning=True):
        handler = object.__new__(account_handler.AccountHandler)
        handler.path = service.MY_PAGE_PATH
        handler.headers = Message()
        handler.headers["Content-Length"] = "4"
        handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
        handler.request_body = b"body"
        handler.server = SimpleNamespace(db=mock.sentinel.db, original_config=(None, None, None))
        handler.signed_protocol_available = mock.Mock(return_value=True)
        handler.send_response = mock.Mock()
        handler.send_header = mock.Mock()
        handler.end_headers = mock.Mock()
        handler.wfile = io.BytesIO()
        handler.respond = mock.Mock(wraps=handler.respond)
        handler.original_response = mock.Mock()
        payload = {"user_id": "example-user", "session_id": "example-session", "device_id": "example-device"}
        with (mock.patch.object(account_handler.wire_protocol, "decode_signed_form", return_value=payload),
              mock.patch.object(service, "supported_character", return_value=character),
              mock.patch.object(service, "response", return_value=b"response"),
              mock.patch.object(account_server.database.player, "save_exists", return_value=save_exists),
              mock.patch.object(numeric_rules, "load_commander_progression",
                                return_value=numeric_rules.load_commander_progression(seed_db())),
              mock.patch.object(numeric_rules, "load_recovery_rules",
                                return_value=numeric_rules.load_recovery_rules(seed_db())),
              mock.patch.object(home_state, "mypage", side_effect=error, return_value=result)):
            capture = self.assertLogs(level="WARNING") if expect_warning else self.assertNoLogs(level="WARNING")
            with capture as logs:
                handler.signed_protocol_post()
        output = logs.output if expect_warning else []
        for line in output:
            for value in payload.values():
                self.assertNotIn(value, line)
            self.assertNotIn("private-error-marker", line)
        return handler, output

    def test_missing_save_and_unsupported_tutorial_have_distinct_reasons(self):
        for exists, reason in ((False, "save_missing"), (True, "tutorial_state_unsupported")):
            handler, logs = self.request(character=None, save_exists=exists)
            handler.respond.assert_called_once_with(409, {"error": "tutorial state unavailable"})
            self.assertEqual(json.loads(logs[0].split("details=", 1)[1])["reason_code"], reason)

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
            (LookupError("private-error-marker"), None),
        )
        for error, reason in cases:
            with self.subTest(reason=reason):
                handler, logs = self.request(error=error)
                handler.respond.assert_called_once_with(
                    409, {"error": "persisted home state unavailable"})
                self.assertEqual(len(logs), 1)
                details = json.loads(logs[0].split("details=", 1)[1])
                self.assertEqual(details.get("reason_code"), reason)
                self.assertIn("exception", details)

    def test_range_and_disappearing_save_are_diagnosable_without_values(self):
        handler, logs = self.request(error=OverflowError("private-error-marker"))
        handler.respond.assert_called_once_with(409, {"error": "home state exceeds client range"})
        self.assertEqual(json.loads(logs[0].split("details=", 1)[1])["exception"]["type"], "OverflowError")
        handler, logs = self.request()
        handler.respond.assert_called_once_with(409, {"error": "save unavailable"})
        self.assertEqual(json.loads(logs[0].split("details=", 1)[1])["reason_code"], "save_unavailable")

    def test_real_formation_failure_logs_safe_context_and_all_field_issues(self):
        character = inventory_tests.CharacterInventoryTests.character(41, 9)
        character["serial_no"] = "private-error-marker\r\nforged-log"
        character["param"].update({"em_name": "private-error-marker", "em_spat": None,
                                   "em_cnat": [], "em_cnat2": False, "book_no": 18})
        character["awake_param"] = "private-error-marker"
        character["session_id"] = "private-error-marker"
        with self.assertRaises(character_inventory.FormationUnavailable) as caught:
            inventory_tests.formation_equipment(character)
        handler, logs = self.request(error=caught.exception)
        handler.respond.assert_called_once_with(409, {"error": "persisted home state unavailable"})
        self.assertEqual(len(logs), 1)
        record = json.loads(logs[0].split("details=", 1)[1])
        self.assertEqual(record["reason_code"], "formation_character_not_cloneable")
        details = record["formation"]
        self.assertEqual(details, caught.exception.diagnostics)
        self.assertEqual(details["instance_identity"]["serial_no"], {"actual_type": "string"})
        self.assertEqual(details["definition_identity"]["book_no"], 18)
        self.assertEqual([(issue["field"], issue["actual"]) for issue in details["issues"]],
                         [("param.em_spat", "null"), ("param.em_cnat", "array"),
                          ("param.em_cnat2", "boolean"), ("awake_param", "string")])
        self.assertNotIn("\r", logs[0])
        self.assertNotIn("\n", logs[0])

    def test_diagnostic_control_characters_are_json_escaped_and_valid_home_is_not_reported(self):
        error = character_inventory.FormationUnavailable(
            "formation_character_not_cloneable", "private-error-marker",
            diagnostics={"source": "fixed-source\r\nnext\tline"})
        _, logs = self.request(error=error)
        self.assertIn(r"fixed-source\r\nnext\tline", logs[0])
        self.assertNotIn("\n", logs[0])
        handler, logs = self.request(result={"numEquipTable": 1}, expect_warning=False)
        handler.respond.assert_not_called()
        handler.original_response.assert_called_once_with(b"response")
        self.assertEqual(logs, [])
