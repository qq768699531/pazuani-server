"""Signed ADV_EVENT requests using explicit stage and area definitions."""
import unittest
from unittest.mock import patch

import database.player
import story_progress
from . import test_simulated_routes


class StoryStageTests(unittest.TestCase):
    setUp = test_simulated_routes.SimulationTests.setUp
    post = test_simulated_routes.SimulationTests.post

    def stages(self):
        return self.post("request_mypage_stage", cam_mode=True, adv_event_mode=True)["stage_array"]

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
            database.player.mark_tutorial_complete(self.db, "1")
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
        database.player.mark_tutorial_complete(self.db, "1")
        with patch.object(story_progress, "parts", return_value={}):
            self.assertEqual(self.stages(), [])
            ordinary = self.post("request_mypage_stage", cam_mode=False, adv_event_mode=False)
            self.assertEqual(ordinary["stage_array"][0]["adv_part_id"], 0)

    def test_locked_story_must_not_fall_through_to_training_with_same_id(self):
        database.player.mark_tutorial_complete(self.db, "1")
        rows = {83: dict(stage_info=dict(stage_id=1), area_info=dict(area_id=1),
                         requires=[[21, 2]], completion=[])}
        with patch.object(story_progress, "parts", return_value=rows):
            locked = self.post("request_mypage_area", stage_id=1, cam_mode=True)
            self.assertEqual(locked["area_array"], [])
            self.post("request_mypage_battle_start", area_id=1, cam_mode=True, expected=400)
            ordinary = self.post("request_mypage_area", stage_id=1, cam_mode=False)
            self.assertEqual(ordinary["area_array"][0]["area_id"], 1)
