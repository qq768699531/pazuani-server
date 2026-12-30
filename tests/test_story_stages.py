"""Signed ADV_EVENT requests using explicit stage and area definitions."""
from database.activities import Activities
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from tests import player_fixtures
from database import core
import database.player
from game import missions
from game import story_progress
from . import test_simulated_routes


class StoryStageTests(test_simulated_routes.SignedRequestCase):
    def stages(self):
        return self.post("request_mypage_stage", cam_mode=True, adv_event_mode=True)["stage_array"]

    def test_two_friends_can_preview_and_finish_the_same_story_together(self):
        for user in ("1", "2"):
            player_fixtures.mark_tutorial_complete(self.db, user)
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)

        def together(action, **payload):
            ready = Barrier(2, timeout=10)

            def send(user, helper):
                params = dict(payload, help_user_id=helper) if action == "request_battleSeq" else payload
                ready.wait()
                return self.post(action, user, **params)

            with ThreadPoolExecutor(2) as pool:
                return list(pool.map(send, ("1", "2"), (2, 1)))

        args = dict(area_id=101, cam_mode=True)
        together("request_battle_friend_list", big_boss=False)
        previews = together("request_mypage_battle_start", **args)
        for user in ("1", "2"):
            self.post("request_adv_part_data", user, adv_part_id=101, area_id=101)
            self.post("request_set_adv_part_play_flag", user, adv_part_id=101, event_type=1)
        sequences = together("request_battleSeq", **args)
        self.assertNotEqual(sequences[0]["return_key"], sequences[1]["return_key"])
        for preview, sequence in zip(previews, sequences):
            self.assertEqual(preview["area_param"]["battle_array"][0]["target_id"],
                             sequence["battle_sequence"][0]["slot_array"][0]["chara_id"])
        together("request_useStamina", **args, use_stamina=-1)
        results = together("request_battle_clr", btlclr_json='{"area_id":101}', b_survival=0,
                           b_sugoroku=0, sugoroku_id=0, puzzle_mission_clear_num=0, medal_boost_rate=1.0)
        self.assertEqual([result["now_stamina"] for result in results], [20, 20])

    def test_story_clear_retry_does_not_reopen_the_run_or_replace_a_mission_report(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.post("request_set_adv_part_play_flag", adv_part_id=101, event_type=1)
        args = dict(area_id=101, cam_mode=True)
        seq = self.post("request_battleSeq", **args, help_user_id=-1)
        self.post("request_useStamina", **args, use_stamina=-1)
        clear = dict(btlclr_json='{"area_id":101}', b_survival=0, b_sugoroku=0, sugoroku_id=0,
                     puzzle_mission_clear_num=0, medal_boost_rate=1.0)
        ready = Barrier(2, timeout=10)

        def settle(_):
            ready.wait()
            return self.post("request_battle_clr", **clear)

        with ThreadPoolExecutor(2) as pool:
            first, retry = pool.map(settle, range(2))
        self.assertEqual(retry, first)
        self.assertEqual((first["now_stamina"], first["get_money"], first["get_exp"]), (20, 0, 0))
        self.assertFalse(self.post("request_battle_return_check", return_key=seq["return_key"])["battle"])
        self.post("request_battle_clr", **dict(clear, puzzle_mission_clear_num=1), expected=400)
        self.post("request_battle_clr", **dict(clear, btlclr_json='{"area_id":102}'), expected=400)
        report = dict.fromkeys((key for key, _, _ in missions.GOALS), 0)
        self.post("request_mission_update_battle_param", **report, defeat_enemy_array=[])
        self.assertEqual(self.post("request_battle_clr", **clear), first)
        self.post("request_mission_update_battle_param", **report, defeat_enemy_array=[1], http=409)
        self.post("request_battleSeq", area_id=102, cam_mode=True, help_user_id=-1)
        self.post("request_battle_clr", **clear, expected=400)

    def test_sequential_events_follow_all_scripts_and_saved_start_receipts(self):
        index = Path(__file__).resolve().parents[1] / "docs/evidence/event_scripts.json"
        groups = json.loads(index.read_text(encoding="utf-8"))["groups"]
        ids = sorted(row["event"] for group, rows in groups.items()
                     if group.startswith("Event_") for row in rows)
        self.assertEqual(len(ids), 75)
        self.assertEqual(self.stages(), [])
        for user in ("1", "2"):
            player_fixtures.mark_tutorial_complete(self.db, user)
        play = "request_set_adv_part_play_flag"
        self.post(play, adv_part_id=102, event_type=1, http=404)
        self.post(play, adv_part_id=101, event_type=2, http=404)
        self.post("request_adv_part_data", adv_part_id=102, area_id=-1, http=404)
        before = self.post("request_update_money")
        report = dict.fromkeys((key for key, _, _ in missions.GOALS), 0)
        for i, event in enumerate(ids):
            stages = self.stages()
            self.assertEqual([s["stage_id"] for s in stages], ids[:i+1])
            self.assertEqual(stages[-1]["new_flag"], 1)
            area = self.post("request_mypage_area", stage_id=event, cam_mode=True)["area_array"][0]
            self.assertEqual(area["area_id"], event)
            preview = self.post("request_mypage_battle_start", area_id=event, cam_mode=True)
            self.assertEqual(preview["area_param"]["area_consumption"], 0)
            data = self.post("request_adv_part_data", adv_part_id=event, area_id=event)
            self.assertEqual(data["start_event_id"], event)
            self.post(play, adv_part_id=event, event_type=1)
            args = dict(area_id=event, cam_mode=True)
            seq = self.post("request_battleSeq", **args, help_user_id=0)
            self.assertEqual(len(seq["battle_sequence"]), 1)
            self.post("request_useStamina", **args, use_stamina=-1)
            result = self.post("request_battle_clr", btlclr_json=json.dumps({"area_id": event}))
            self.assertEqual((result["now_stamina"], result["get_money"], result["get_exp"]), (20, 0, 0))
            self.post("request_mission_update_battle_param", **report, defeat_enemy_array=[])
        self.assertEqual(self.post("request_update_money"), before)
        self.post(play, adv_part_id=101, event_type=1)
        self.assertEqual(len(database.player.played_story_events(self.db, "1")), 75)
        self.assertTrue(all(stage["clr_flag"] for stage in self.stages()))
        other = self.post("request_mypage_stage", user="2", cam_mode=True, adv_event_mode=True)
        self.assertEqual([s["stage_id"] for s in other["stage_array"]], [101])

    def test_story_playback_enters_free_replayable_battle(self):
        for user in ("1", "2"):
            player_fixtures.mark_tutorial_complete(self.db, user)
        args = dict(area_id=101, cam_mode=True)
        self.post("request_battleSeq", area_id=102, cam_mode=True, expected=400)
        preview = self.post("request_mypage_battle_start", **args)["area_param"]
        self.assertEqual((preview["area_id"], preview["area_consumption"], preview["area_ryo"]), (101, 0, 0))
        battle, = preview["battle_array"]
        self.assertEqual((battle["stage_id"], battle["area_id"]), (101, 101))
        self.post("request_adv_part_data", adv_part_id=101, area_id=101)
        self.post("request_set_adv_part_play_flag", adv_part_id=101, event_type=1)
        seq = self.post("request_battleSeq", **args, help_user_id=0)
        slot = seq["battle_sequence"][0]["slot_array"][0]
        self.assertEqual((slot["chara_id"], slot["param"]["em_race"]), (battle["target_id"], 1))
        self.assertFalse(seq["boss_get_info"]["get_flag"])
        key = dict(return_key=seq["return_key"])
        self.assertTrue(self.post("request_battle_return_check", **key)["battle"])
        self.assertFalse(self.post("request_battle_return_check", "2", **key)["battle"])
        self.post("request_useStamina", **args, use_stamina=1, http=400)
        for _ in range(2):
            self.post("request_useStamina", **args, use_stamina=-1)
            self.assertEqual(seq, self.post("request_battleSeq", **args, help_user_id=0))
        self.post("request_battle_clr", btlclr_json='{"area_id":102}', expected=400)
        clear = dict(btlclr_json='{"area_id":101,"money":999}')
        self.post("request_battle_clr", "2", **clear, expected=400)
        result = self.post("request_battle_clr", **clear)
        self.assertEqual((result["now_stamina"], result["now_bp"]), (20, 3))
        self.assertEqual((result["get_money"], result["get_exp"], result["chara_array"]), (0, 0, []))
        self.assertFalse(self.post("request_battle_return_check", **key)["battle"])
        self.post("request_battle_clr", **clear, expected=400)
        self.assertNotEqual(self.post("request_battleSeq", **args, help_user_id=0)["return_key"], seq["return_key"])
        self.assertEqual([row["stage_id"] for row in self.stages()], [101, 102])

    def test_story_mission_report_does_not_replace_pending_training_counters(self):
        test_simulated_routes.configure_ordinary_area(self.db)
        player_fixtures.mark_tutorial_complete(self.db, "1")
        training = self.post("request_battleSeq", area_id=1, cam_mode=False, help_user_id=0)
        self.post("request_battleSeq", area_id=101, cam_mode=True, help_user_id=0)
        self.post("request_battle_clr", btlclr_json='{"area_id":101}')
        report = dict.fromkeys((key for key, _, _ in missions.GOALS), 3)
        self.post("request_mission_update_battle_param", **report, defeat_enemy_array=[])
        with core.transaction(self.db, Activities) as tx:
            self.assertEqual(tx.value("1", "run.max_chain_num"), 0)
        self.assertEqual(self.post("request_battleSeq", area_id=1, cam_mode=False, help_user_id=0), training)
        self.post("request_mission_update_battle_param", **report, defeat_enemy_array=[], http=409)

    def test_stages_follow_defined_prerequisites_and_ids(self):
        rows = {}
        for part, stage, area in ((101, 32, 43), (103, 33, 45)):
            rows[part] = dict(advPartId=part, area_id=area,
                              stage_info=dict(stage_id=stage, adv_part_id=part, stage_name=str(part)),
                              area_info=dict(area_id=area, area_name=str(area), clr_flag=0, new_flag=1),
                              area_param=dict(area_id=area, area_consumption=4),
                              requires=[] if part == 101 else [[101, 2]], completion=[[part, 2]])
        with patch.object(story_progress, "parts", return_value=rows):
            self.assertEqual(self.stages(), [])
            player_fixtures.mark_tutorial_complete(self.db, "1")
            self.assertEqual(self.stages(), [rows[101]["stage_info"]])
            def areas(stage):
                return self.post("request_mypage_area", stage_id=stage, cam_mode=True)["area_array"]
            self.assertEqual(areas(33), [])
            self.assertEqual(areas(32), [rows[101]["area_info"]])
            args = dict(area_id=43, cam_mode=True)
            preview = self.post("request_mypage_battle_start", **args)["area_param"]
            self.assertEqual(preview, rows[101]["area_param"])
            self.post("request_battleSeq", **args, expected=400)
            database.player.record_story_played(self.db, "1", 101, 1)
            self.assertEqual(areas(33), [])
            database.player.record_story_played(self.db, "1", 101, 2)
            self.assertEqual(areas(32)[0]["clr_flag"], 1)
            self.assertEqual(areas(33), [rows[103]["area_info"]])

    def test_missing_story_preserves_independent_training(self):
        test_simulated_routes.configure_ordinary_area(self.db)
        player_fixtures.mark_tutorial_complete(self.db, "1")
        with patch.object(story_progress, "parts", return_value={}):
            self.assertEqual(self.stages(), [])
            ordinary = self.post("request_mypage_stage", cam_mode=False, adv_event_mode=False)
            self.assertEqual(ordinary["stage_array"][0]["adv_part_id"], 0)

    def test_locked_story_must_not_fall_through_to_training_with_same_id(self):
        test_simulated_routes.configure_ordinary_area(self.db)
        player_fixtures.mark_tutorial_complete(self.db, "1")
        rows = {83: dict(stage_info=dict(stage_id=1), area_info=dict(area_id=1),
                         requires=[[21, 2]], completion=[])}
        with patch.object(story_progress, "parts", return_value=rows):
            locked = self.post("request_mypage_area", stage_id=1, cam_mode=True)
            self.assertEqual(locked["area_array"], [])
            self.post("request_mypage_battle_start", area_id=1, cam_mode=True, expected=400)
            ordinary = self.post("request_mypage_area", stage_id=1, cam_mode=False)
            self.assertEqual(ordinary["area_array"][0]["area_id"], 1)
