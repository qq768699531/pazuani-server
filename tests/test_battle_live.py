"""Published v63000 battle requests, without replacing the dispatcher or whitelist."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor

import database.player
from tests.fixtures import publish_story
from tests.test_simulated_routes import SignedRequestCase


class LiveBattleTests(SignedRequestCase):
    def setUp(self):
        super().setUp()
        database.player.mark_tutorial_complete(self.db, "1")

    def test_only_unlocked_story_is_listed_without_normal_definitions(self):
        stage = self.post("request_mypage_stage", cam_mode=True, adv_event_mode=True)
        self.assertEqual([row["stage_id"] for row in stage["stage_array"]], [101])
        area = self.post("request_mypage_area", cam_mode=True, stage_id=101)
        self.assertEqual([row["area_id"] for row in area["area_array"]], [101])
        for cam in (False, True):
            self.post("request_mypage_stage", cam_mode=cam, adv_event_mode=False, expected=400)
            self.post("request_mypage_area", cam_mode=cam, stage_id=1, expected=400)
            self.post("request_battleSeq", cam_mode=cam, area_id=1, help_user_id=0, expected=400)
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 20)

    def test_story_battle_resumes_same_board_and_settles_once(self):
        args = dict(cam_mode=True, area_id=101)
        before = self.post("request_dukan")
        preview = self.post("request_mypage_battle_start", **args)["area_param"]
        self.assertEqual(self.post("request_dukan"), before)
        self.assertEqual((preview["area_consumption"], preview["area_ryo"]), (0, 0))
        self.post("request_set_adv_part_play_flag", adv_part_id=101, event_type=1)
        seq = self.post("request_battleSeq", **args, help_user_id=0)
        enemy = seq["battle_sequence"][0]["slot_array"][0]
        self.assertEqual(enemy["chara_id"], preview["battle_array"][0]["target_id"])
        self.assertEqual(enemy["param"]["em_hpmax"], 1)
        key = dict(return_key=seq["return_key"])
        self.assertTrue(self.post("request_battle_return_check", **key)["battle"])
        self.assertFalse(self.post("request_battle_return_check", "2", **key)["battle"])
        self.post("request_useStamina", **args, use_stamina=-1)
        self.assertEqual(self.post("request_battleSeq", **args, help_user_id=0), seq)
        clear = dict(btlclr_json='{"area_id":101,"get_money":1000000}', b_survival=0,
                     b_sugoroku=0, sugoroku_id=0, puzzle_mission_clear_num=0, medal_boost_rate=1.0)
        result = self.post("request_battle_clr", **clear)
        self.assertEqual((result["now_stamina"], result["get_money"], result["get_exp"]), (20, 0, 0))
        self.assertFalse(self.post("request_battle_return_check", **key)["battle"])
        self.post("request_battle_clr", **clear, expected=400)

    def test_result_can_apply_each_level_before_returning_home(self):
        area = dict(stage_id=3, stage_name="Test", adv_part_id=0, area_id=4, area_name="First",
                    requires=[], area_consumption=4, money=8, exp=400, bg_id=3, bgm_id=1,
                    boss_bgm_id=2, game_time=60, enemies=[dict(chara_id=73, lv=2)])
        (self.db.runtime / "battle_v63000.json").write_text(json.dumps([area]), encoding="utf-8")
        args = dict(cam_mode=False, area_id=4)
        self.post("request_mypage_battle_start", **args)
        self.post("request_battleSeq", **args, help_user_id=0)
        self.post("request_useStamina", **args, use_stamina=-1)
        result = self.post("request_battle_clr", btlclr_json='{"area_id":4}', b_survival=0,
                           b_sugoroku=0, sugoroku_id=0, puzzle_mission_clear_num=0, medal_boost_rate=1.0)
        levels = result["lv_param"]
        self.assertEqual([(row["pl_lv"], row["pl_nextexp"], row["pl_maxconsumption"]) for row in levels],
                         [(1, 100, 20), (2, 221, 20), (3, 365, 20), (4, 534, 25)])
        home = self.post("request_mypage")
        user = home["user_status"]
        self.assertEqual((user["lv"], user["exp"], user["stamina"], user["bp"]),
                         (4, 400, result["now_stamina"], result["now_bp"]))
        for key in ("pl_nextexp", "pl_maxconsumption", "pl_maxcost", "pl_maxfriend"):
            self.assertEqual(levels[-1][key], home["lv_status"][key])

    def test_configured_area_spends_once_then_unlocks_next_on_settlement(self):
        first = dict(stage_id=12, stage_name="Test", adv_part_id=36, area_id=17, area_name="First", requires=[],
                     area_consumption=4, money=93, exp=21, bg_id=3, bgm_id=1, boss_bgm_id=2,
                     game_time=60, enemies=[dict(chara_id=73, lv=2), dict(chara_id=89, lv=5)])
        next_area = dict(first, area_id=18, area_name="Second", requires=[17])
        path = self.db.runtime / "battle_v63000.json"
        path.write_text(json.dumps([first, next_area]), encoding="utf-8")
        mode = dict(cam_mode=False)
        start = dict(**mode, area_id=17)
        self.post("request_battleSeq", **start, help_user_id=0, expected=400)
        story = self.db.runtime / "story_v63000.json"
        parts = [dict(stage_info=dict(stage_id=12, stage_name="Test", adv_part_id=36),
                      area_info=dict(area_id=area, area_name=name, area_consumption=4, num_battle=2),
                      response=dict(advPartId=part, area_id=area, start_event_id=part,
                                    top_event_id=0, end_event_id=0, home_event_id=0),
                      requires=[], completion=[[part, 1]], home_stock=False)
                 for area, name, part in ((17, "First", 202), (18, "Second", 203))]
        story.write_text(json.dumps(dict(parts=parts, characters=[])), encoding="utf-8")
        publish_story(self.db, story)
        stage = self.post("request_mypage_stage", **mode, adv_event_mode=False)["stage_array"]
        self.assertEqual([(s["stage_id"], s["stage_name"]) for s in stage], [(12, "Test")])
        def areas():
            return self.post("request_mypage_area", **mode, stage_id=12)["area_array"]
        self.assertEqual([(a["area_id"], a["num_battle"]) for a in areas()], [(17, 2)])
        self.post("request_battleSeq", **mode, area_id=18, help_user_id=0, expected=400)
        preview = self.post("request_mypage_battle_start", **start)["area_param"]
        self.assertEqual([w["target_id"] for w in preview["battle_array"]], [73, 89])
        event = self.post("request_adv_part_data", adv_part_id=stage[0]["adv_part_id"], area_id=17)
        self.assertEqual((event["advPartId"], event["start_event_id"]), (202, 202))
        self.post("request_set_adv_part_play_flag", adv_part_id=202, event_type=1)
        self.post("request_useStamina", **start, use_stamina=-1, expected=400)
        seq = self.post("request_battleSeq", **start, help_user_id=0)
        self.assertEqual([w["slot_array"][0]["lv"] for w in seq["battle_sequence"]], [2, 5])
        self.assertEqual([(s["param"]["em_money"], s["param"]["em_exp"])
                          for w in seq["battle_sequence"] for s in w["slot_array"]], [(0, 0), (93, 21)])
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 20)
        self.post("request_battle_clr", btlclr_json='{"area_id":17}', expected=400)
        for _ in range(2):
            self.post("request_useStamina", **start, use_stamina=-1)
            self.assertEqual(self.post("request_battleSeq", **start, help_user_id=0), seq)
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 16)
        key = dict(return_key=seq["return_key"])
        self.assertTrue(self.post("request_battle_return_check", **key)["battle"])
        first["money"] = 111
        path.write_text(json.dumps([first, next_area]), encoding="utf-8")
        balance = self.post("request_update_money")["money"]
        result = dict(btlclr_json='{"area_id":17,"money":999999}', b_survival=0, b_sugoroku=0,
                      sugoroku_id=0, puzzle_mission_clear_num=0, medal_boost_rate=1.0)
        cleared = self.post("request_battle_clr", **result)
        self.assertEqual((cleared["get_money"], cleared["get_exp"]), (93, 21))
        self.post("request_battle_clr", **result, expected=400)
        self.assertFalse(self.post("request_battle_return_check", **key)["battle"])
        self.assertEqual(self.post("request_update_money")["money"], balance + 93)
        self.assertEqual([(a["area_id"], a["clr_flag"]) for a in areas()], [(17, 1), (18, 0)])

    def test_mission_counters_require_settlement_and_cannot_change_on_retry(self):
        report = dict(max_chain_num=5, sp_attack_num=1, enemy_dead_num=1, defeat_enemy_array=[],
                      delete_block_fire_num=0, delete_block_ice_num=0, delete_block_storm_num=4,
                      delete_block_holy_num=0, delete_block_magic_num=0, delete_block_life_num=0)
        action = "request_mission_update_battle_param"
        self.post(action, **report, http=409)
        self.post("request_battleSeq", area_id=101, cam_mode=True, help_user_id=0)
        self.post("request_battle_clr", btlclr_json='{"area_id":101}')
        for _ in range(2):
            self.post(action, **report)
        self.post(action, **dict(report, max_chain_num=8), http=409)
        self.post("request_battleSeq", area_id=101, cam_mode=True, help_user_id=0)
        self.post(action, **report, http=409)

    def test_cross_area_start_and_duplicate_charges_preserve_paid_battle(self):
        rows = [dict(stage_id=3, stage_name="Test", adv_part_id=0, area_id=i, area_name=str(i),
                     requires=[], area_consumption=4, money=8, exp=5, bg_id=3, bgm_id=1,
                     boss_bgm_id=2, game_time=60, enemies=[dict(chara_id=73, lv=2)]) for i in (4, 5)]
        (self.db.runtime / "battle_v63000.json").write_text(json.dumps(rows), encoding="utf-8")
        args = dict(cam_mode=False, area_id=4)
        self.post("request_battleSeq", cam_mode=False, area_id=6, help_user_id=0, expected=400)
        ready = threading.Barrier(2)

        def paired(action, **fields):
            ready.wait(timeout=5)
            return self.post(action, **args, **fields)

        with ThreadPoolExecutor(max_workers=2) as pool:
            seq, retry = [job.result() for job in
                          [pool.submit(paired, "request_battleSeq", help_user_id=0) for _ in range(2)]]
            self.assertEqual(seq, retry)
            jobs = [pool.submit(paired, "request_useStamina", use_stamina=-1) for _ in range(2)]
            for job in jobs:
                job.result()
        other = self.post("request_battleSeq", area_id=5, cam_mode=False, help_user_id=0)
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 16)
        self.assertTrue(self.post("request_battle_return_check", return_key=seq["return_key"])["battle"])
        self.assertEqual(self.post("request_battleSeq", **args, help_user_id=0), seq)
        self.post("request_battle_clr", btlclr_json='{"area_id":5}', expected=400)
        self.post("request_battle_clr", btlclr_json='{"area_id":4}')
        self.assertFalse(self.post("request_battle_return_check", return_key=seq["return_key"])["battle"])
        self.assertTrue(self.post("request_battle_return_check", return_key=other["return_key"])["battle"])
