import unittest
from types import SimpleNamespace

import database.player
import service
import signed_player_routes
import tutorial_catalog
from . import test_character_definitions, test_simulated_routes


class TrainingStoryTests(unittest.TestCase):
    setUp = test_simulated_routes.SimulationTests.setUp
    post = test_simulated_routes.SimulationTests.post

    def test_training_preview_and_story_allow_battle_start(self):
        user = "2"
        database.player.mark_tutorial_complete(self.db, user)
        stage = self.post("request_mypage_stage", user, cam_mode=False, adv_event_mode=False)["stage_array"][0]
        area = self.post("request_mypage_area", user, stage_id=stage["stage_id"], cam_mode=False)["area_array"][0]
        start = dict(area_id=area["area_id"], cam_mode=False)
        preview = self.post("request_mypage_battle_start", user, **start)["area_param"]
        story = self.post("request_adv_part_data", user, adv_part_id=stage["adv_part_id"], area_id=area["area_id"])
        self.assertEqual(story, dict(advPartId=0, area_id=1, top_event_id=0,
                                     start_event_id=0, end_event_id=0, home_event_id=0))
        self.assertEqual(preview["area_id"], story["area_id"])
        compo = self.post("request_battle_compo", user, help=0, discovery=0, big_boss=False)
        self.assertEqual(compo["equip_array"][0]["char_id"], 73)
        seq = self.post("request_battleSeq", user, **start, help_user_id=0)
        self.assertTrue(seq["return_key"])
        self.assertTrue(seq["battle_sequence"])

    def test_only_unlocked_training_key_bypasses_tutorial_lookup(self):
        rows = test_character_definitions.tutorial_rows()
        server = SimpleNamespace(db=self.db, tutorial_definitions=tutorial_catalog.parse(rows, self.catalog))
        handler = SimpleNamespace(path=service.ADV_PART_PATH, server=server)
        payload = dict(user_id="2", session_id="s", device_id="d", adv_part_id=0, area_id=1)
        with self.assertRaises(tutorial_catalog.StoryUnavailable):
            signed_player_routes.dispatch(handler, payload)
        for completed in (False, True):
            if completed:
                database.player.mark_tutorial_complete(self.db, "2")
            replay = dict(payload, adv_part_id=6, area_id=-1)
            self.assertEqual(signed_player_routes.dispatch(handler, replay), rows[1]["stories"][0]["response"])
        for part, area in ((0, 2), (6, 1)):
            with self.assertRaises(tutorial_catalog.StoryUnavailable):
                signed_player_routes.dispatch(handler, dict(payload, adv_part_id=part, area_id=area))
        with self.assertRaises(ValueError):
            signed_player_routes.dispatch(handler, dict(payload, adv_part_id=False))
