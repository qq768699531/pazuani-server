import json
from pathlib import Path
import tempfile
import unittest

from client import action_fields, service
from tools import audit_client_routes as audit


class ClientRouteAudit(unittest.TestCase):
    def test_clear_uses_encoded_area_and_preserves_only_original_receipt_fields(self):
        result = dict(b_survival=0, b_sugoroku=0, sugoroku_id=0, puzzle_mission_clear_num=0,
                      medal_boost_rate=1.0, btlclr_json='{ "area_id": 12 }')
        request = dict(result, area_id=99, clear_request={}, session_id="session")
        decoded = action_fields.battle("battle_clr", request)
        self.assertEqual(decoded["area_id"], 12)
        self.assertEqual(decoded["clear_request"], result)
        self.assertEqual(request["area_id"], 99)
        extra = dict(request, btlclr_json='{"area_id":12,"other":0}')
        self.assertIsNone(action_fields.battle("battle_clr", extra)["clear_request"])

    def test_http_observations_and_business_codes_remain_separate(self):
        samples = [
            'HTTP time=x method=GET path="/~app03/v63000/request_app_version.php" status=200 handler=version',
            'Signed business error path=/~app03/v63000/request_quest_user_update.php response_id=2502 reason=x',
            'HTTP time=x method=POST path="/~app03/v63000/request_quest_user_update.php" status=200 handler=signed_protocol',
            'HTTP time=x method=POST path="/~app03/v63000/request_quest_user_update.php" status=409 handler=signed_protocol',
            'HTTP time=x method=POST path="/~app03/v63000/request_stock_add.php" status=200 handler=signed_protocol',
        ]
        report = audit.summarize(samples)
        self.assertEqual((report["routes"], report["enabled"], report["observed_200"]), (189, 187, 2))
        self.assertEqual(len(report["unobserved_200"]), 185)
        self.assertIn(service.TEMPORARY_CREDENTIAL_PATH, report["unobserved_200"])
        self.assertEqual(report["closed_200"], ["/~app03/v63000/request_stock_add.php"])
        self.assertEqual(report["business_errors"], {
            "/~app03/v63000/request_quest_user_update.php": {"2502 RETCODE_QUEST_OUTSIDE_PERIOD": 1}})
        self.assertEqual(report["http_errors"], {
            "/~app03/v63000/request_quest_user_update.php": {"409": 1}})

    def test_exclude_wrong_methods_and_handlers_and_never_copy_untrusted_log_content(self):
        path = service.VERSION_PATH
        samples = [
            f'HTTP time=x method=POST path="{path}" status=200 handler=signed_protocol',
            f'HTTP time=x method=GET path="{path}" status=200 handler=resource',
            f'HTTP time=x method=GET path="{path}" status=200 handler=signed_protocol',
            f'HTTP time=x method=GET path="{service.TEMPORARY_CREDENTIAL_PATH}" status=200 handler=version',
            'HTTP time=x method=GET path="/~app03/v63000/private.php?secret" status=404 handler=unmatched',
            'Signed business error path=/private response_id=2502 reason=secret',
            'OBS private user data',
        ]
        report = audit.summarize(samples)
        self.assertEqual(report["observed_200"], 0)
        for value in ("secret", "private"):
            self.assertNotIn(value, json.dumps(report))

    def test_duplicate_log_inputs_do_not_inflate_the_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "one.log"
            log.write_text('WARNING Signed business error path=/~app03/v63000/request_quest.php '
                           'response_id=2502 reason=business\n', encoding="utf-8")
            report = audit.summarize(audit.lines([str(log), str(log.with_name("*.log"))]))
            self.assertEqual(report["business_errors"]["/~app03/v63000/request_quest.php"],
                             {"2502 RETCODE_QUEST_OUTSIDE_PERIOD": 1})
