"""Approved payout for recorded survival ryo when a run is abandoned."""

from unittest.mock import patch

from game import server_clock
from tests import test_challenge_live
from tests.test_simulated_routes import SignedRequestCase


class SurvivalPending(SignedRequestCase):
    setUp = test_challenge_live.ChallengeTests.setUp

    def checkpoint(self):
        self.before = self.post("request_mypage")["user_status"]["ryo"]
        menu = self.post("request_survival")
        row, = menu["survival_data"]
        self.start = dict(area_id=row["stage_data"][0], cam_mode=True, help_user_id=-1,
                          del_item=1, last_area=0)
        self.first = self.post("request_survival_event_start", **self.start)
        self.assertEqual(self.post("request_survival_event_start", **self.start), self.first)
        self.post("request_useStamina", area_id=-1, cam_mode=True, use_stamina=row["em_need_morale"])
        self.post("request_survival_area_clear", survival_id=menu["survival_id"],
                  difficulty=row["em_difficulty"], area_index=0, reward_id=row["em_reward_id"],
                  cam_mode=True)
        self.assertEqual(self.post("request_update_money")["money"], self.before)
        return row

    def restart(self):
        fresh = self.post("request_survival_event_start", **self.start)
        self.assertNotEqual(fresh["m_battle_sequence"]["return_key"],
                            self.first["m_battle_sequence"]["return_key"])
        self.assertEqual(self.post("request_survival_event_start", **self.start), fresh)
        self.assertEqual(self.post("request_update_money")["money"], self.before + 50)
        self.assertEqual(fresh["m_user_data"]["m_course_data"][0]["m_times"], 0)

    def test_restart_after_first_checkpoint_pays_once_and_spends_another_entry(self):
        row = self.checkpoint()
        self.restart()
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 20 - 2 * row["em_need_morale"])

    def test_expired_between_areas_mypage_pays_only_cleared_area_before_restart(self):
        now = server_clock.unix_seconds()
        with patch("game.server_clock.unix_seconds", return_value=now):
            row = self.checkpoint()
            self.post("request_survival_event_start", **dict(self.start, area_id=row["stage_data"][1], del_item=0))
        with patch("game.server_clock.unix_seconds", return_value=now + 86399):
            self.assertEqual(self.post("request_mypage")["user_status"]["ryo"], self.before)
        with patch("game.server_clock.unix_seconds", return_value=now + 86400):
            for _ in range(2):
                self.assertEqual(self.post("request_mypage")["user_status"]["ryo"], self.before + 50)
            self.restart()

    def test_expired_restart_without_mypage_pays_the_replaced_run(self):
        now = server_clock.unix_seconds()
        with patch("game.server_clock.unix_seconds", return_value=now):
            self.checkpoint()
        with patch("game.server_clock.unix_seconds", return_value=now + 86400):
            self.restart()
