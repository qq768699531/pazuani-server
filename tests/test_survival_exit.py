"""Leave a survival course after the current area's rewards are confirmed."""

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Barrier

from tests import player_fixtures
from game import character_inventory, wallet
from tests import test_challenge_live
from tests.test_simulated_routes import SignedRequestCase


class SurvivalExit(SignedRequestCase):
    setUp = test_challenge_live.ChallengeTests.setUp

    def test_two_new_players_can_finish_their_first_course_and_report_the_last_wave(self):
        character_inventory.acquire_starter(self.db, "2", 0, 1, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "2")
        ready = Barrier(2, timeout=15)

        def complete(user):
            initial = self.post("request_mypage", user)["user_status"]
            menu = self.post("request_survival", user)
            row, = menu["survival_data"]
            course = dict(survival_id=menu["survival_id"], difficulty=row["em_difficulty"])
            for index, area in enumerate(row["stage_data"]):
                seq = self.post("request_survival_event_start", user, area_id=area, help_user_id=-1,
                                cam_mode=True, del_item=int(index == 0),
                                last_area=int(index == row["em_stage_num"] - 1))
                if not index:
                    self.post("request_useStamina", user, area_id=-1, cam_mode=True,
                              use_stamina=row["em_need_morale"])
                ready.wait()
                self.post("request_survival_area_clear", user, **course, cam_mode=True,
                          area_index=index, reward_id=row["em_reward_id"])
            battle = seq["m_battle_sequence"]
            # MyPageResult refreshes the wallet before reporting the course.
            before_clear = self.post("request_mypage", user)["user_status"]
            self.assertEqual(before_clear["ryo"], initial["ryo"])
            ready.wait()
            result = self.post("request_battle_clr", user, b_survival=1, b_sugoroku=0,
                               btlclr_json=json.dumps(dict(area_id=row["stage_data"][0])),
                               sugoroku_id=0, puzzle_mission_clear_num=0, medal_boost_rate=battle["medal_boost_rate"])
            # 0x6CB174–0x6CB1D4 enumerates the active sequence, not earlier areas.
            enemies = [s["chara_id"] for wave in battle["battle_sequence"] for s in wave["slot_array"]]
            self.post("request_mission_update_battle_param", user,
                      max_chain_num=1, sp_attack_num=0, enemy_dead_num=len(enemies),
                      delete_block_fire_num=4, delete_block_ice_num=0, delete_block_storm_num=0,
                      delete_block_holy_num=0, delete_block_magic_num=0, delete_block_life_num=0,
                      defeat_enemy_array=enemies)
            self.post("request_survival_user_update", user, **course, times=1, stage_num=0)
            refreshed = self.post("request_mypage", user)["user_status"]
            self.assertEqual(refreshed["ryo"], before_clear["ryo"] + 165)
            return result["clr_num"]

        with ThreadPoolExecutor(2) as pool:
            runs = [pool.submit(complete, user) for user in ("1", "2")]
            try:
                self.assertEqual([f.result() for f in as_completed(runs)], [1, 1])
            finally:
                ready.abort()

    def test_exit_at_a_checkpoint_preserves_only_earned_rewards_and_closes_the_run(self):
        stage = dict(survival_id=1, difficulty=1)
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 15)
        row, = self.post("request_survival")["survival_data"]
        self.assertEqual(row["em_need_morale"], 3)
        first, second, last = row["stage_data"]
        before = wallet.balance(self.db, "1")["money"]
        start = dict(cam_mode=True, help_user_id=-1, del_item=1, last_area=0, area_id=first)
        for index, area in enumerate((first, second)):
            seq = self.post("request_survival_event_start", **dict(start, area_id=area, del_item=int(not index)))
            self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 12)
            clear = dict(btlclr_json=json.dumps(dict(area_id=first)), b_survival=1, b_sugoroku=0)
            self.post("request_battle_clr", **clear, expected=400)
            self.post("request_survival_area_clear", **stage, cam_mode=True, area_index=index,
                      reward_id=row["em_reward_id"])

        self.assertEqual(self.post("request_mypage")["user_status"]["ryo"], before)
        self.post("request_battle_clr", **dict(clear, btlclr_json=json.dumps(dict(area_id=second))), expected=400)
        result = self.post("request_battle_clr", **clear)
        self.assertEqual(self.post("request_battle_clr", **clear), result)
        self.assertEqual([item["m_num"] for item in result["survivla_get_item"]], [50, 55])
        self.assertEqual((result["get_exp"], result["clr_num"], result["now_stamina"]), (0, 0, 12))
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 12)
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
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 9)
