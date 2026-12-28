"""Battle point recovery on signed strong-enemy confirmations."""

from unittest.mock import patch

from game import server_clock
from tests import test_challenge_live
from tests.test_simulated_routes import SignedRequestCase


class ToughEnemyRecovery(SignedRequestCase):
    setUp = test_challenge_live.ChallengeTests.setUp

    def test_confirmation_and_retries_report_time_to_full_without_charging_again(self):
        now = server_clock.unix_seconds()
        with patch("game.server_clock.unix_seconds", return_value=now):
            top = self.post("request_tough_enemy")
            row = top["tough_enemy_data"][0]
            ready = self.post("request_tough_enemy_ready", tough_enemy_id=top["tough_enemy_id"],
                              area_id=row["em_area_id"], difficulty=row["em_difficulty"])
            rate = ready["m_bpRates"][1]
            self.assertEqual(rate["m_point"], 2)
            self.post("request_tough_enemy_event_start", area_id=row["em_area_id"], help_user_id=-1,
                      cam_mode=True, attack_rate=rate["m_atkRate"], em_tough_enemy_id=top["tough_enemy_id"],
                      em_difficulty=row["em_difficulty"])
            self.post("request_tough_enemy_useBp", useBp=1, expected=2500)
            self.assertEqual(self.post("request_mypage")["user_status"]["bp"], 3)
            self.assertEqual(self.post("request_tough_enemy_useBp", useBp=2), {"m_bp_rec_all": 7200})
        for elapsed, remaining, bp in ((60, 7140, 1), (3600, 3600, 2), (7200, 0, 3)):
            with patch("game.server_clock.unix_seconds", return_value=now + elapsed):
                self.assertEqual(self.post("request_tough_enemy_useBp", useBp=2), {"m_bp_rec_all": remaining})
                self.assertEqual(self.post("request_mypage")["user_status"]["bp"], bp)
