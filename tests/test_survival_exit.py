"""Leave a survival course after the current area's rewards are confirmed."""

import json

from game import wallet
from tests import test_challenge_live
from tests.test_simulated_routes import SignedRequestCase


class SurvivalExit(SignedRequestCase):
    setUp = test_challenge_live.ChallengeTests.setUp

    def test_exit_at_a_checkpoint_preserves_only_earned_rewards_and_closes_the_run(self):
        stage = dict(survival_id=1, difficulty=1)
        row, = self.post("request_survival")["survival_data"]
        first, second, last = row["stage_data"]
        before = wallet.balance(self.db, "1")["money"]
        start = dict(cam_mode=True, help_user_id=-1, del_item=1, last_area=0, area_id=first)
        for index, area in enumerate((first, second)):
            seq = self.post("request_survival_event_start", **dict(start, area_id=area, del_item=int(not index)))
            clear = dict(btlclr_json=json.dumps(dict(area_id=area)), b_survival=1, b_sugoroku=0)
            self.post("request_battle_clr", **clear, expected=400)
            self.post("request_survival_area_clear", **stage, cam_mode=True, area_index=index,
                      reward_id=row["em_reward_id"])

        result = self.post("request_battle_clr", **clear)
        self.assertEqual(self.post("request_battle_clr", **clear), result)
        self.assertEqual([item["m_num"] for item in result["survivla_get_item"]], [50, 55])
        self.assertEqual((result["get_exp"], result["clr_num"], result["now_stamina"]), (0, 0, 17))
        self.assertEqual(wallet.balance(self.db, "1")["money"], before + 105)
        self.post("request_survival_user_update", **stage, times=1, stage_num=0, expected=2012)
        self.post("request_survival_user_update", **stage, times=0, stage_num=2)
        self.post("request_support_bonus", myId=1, tgtId=-1, point=0, isFriend=True)
        key = seq["m_battle_sequence"]["return_key"]
        self.assertFalse(self.post("request_battle_return_check", return_key=key)["battle"])
        self.post("request_survival_event_start", **dict(start, area_id=last, del_item=0, last_area=1),
                  expected=2012)
        fresh = self.post("request_survival_event_start", **start)
        self.assertNotEqual(fresh["m_battle_sequence"]["return_key"], key)
        self.assertEqual(fresh["m_user_data"]["m_course_data"][0]["m_times"], 0)
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 14)
