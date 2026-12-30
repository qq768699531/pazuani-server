import unittest
from types import SimpleNamespace

from tests import player_fixtures
from client import service
from client import signed_player_routes
from game import tutorial_catalog
from . import test_character_definitions, test_simulated_routes


class TrainingStoryTests(unittest.TestCase):
    setUp = test_simulated_routes.SimulationTests.setUp
    post = test_simulated_routes.SimulationTests.post

    def test_training_preview_does_not_create_a_story_assignment(self):
        user = "2"
        player_fixtures.mark_tutorial_complete(self.db, user)
        stage = self.post("request_mypage_stage", user, cam_mode=False, adv_event_mode=False)["stage_array"][0]
        area = self.post("request_mypage_area", user, stage_id=stage["stage_id"], cam_mode=False)["area_array"][0]
        start = dict(area_id=area["area_id"], cam_mode=False)
        preview = self.post("request_mypage_battle_start", user, **start)["area_param"]
        self.assertEqual(preview["area_id"], area["area_id"])
        self.post("request_adv_part_data", user, adv_part_id=stage["adv_part_id"], area_id=area["area_id"],
                  http=404)
        compo = self.post("request_battle_compo", user, help=0, discovery=0, big_boss=False)
        self.assertEqual(compo["equip_array"][0]["char_id"], 73)
        seq = self.post("request_battleSeq", user, **start, help_user_id=0)
        self.assertTrue(seq["return_key"])
        self.assertTrue(seq["battle_sequence"])

    def test_tutorial_replay_requires_exact_selection_and_area(self):
        rows = test_character_definitions.tutorial_rows()
        server = SimpleNamespace(db=self.db, character_catalog=self.catalog,
                                 tutorial_definitions=tutorial_catalog.parse(rows, self.catalog))
        handler = SimpleNamespace(path=service.ADV_PART_PATH, server=server)
        payload = dict(user_id="2", session_id="s", device_id="d", adv_part_id=0, area_id=1)
        self.post("request_adv_part_data", user="2", adv_part_id=0, area_id=1, http=404)
        for completed in (False, True):
            if completed:
                player_fixtures.mark_tutorial_complete(self.db, "2")
            replay = dict(payload, adv_part_id=6, area_id=-1)
            self.assertEqual(signed_player_routes.dispatch(handler, replay), rows[1]["stories"][0]["response"])
        self.post("request_adv_part_data", user="2", adv_part_id=0, area_id=2, http=404)
        with self.assertRaises(tutorial_catalog.StoryUnavailable):
            signed_player_routes.dispatch(handler, dict(payload, adv_part_id=6, area_id=1))
        with self.assertRaises(ValueError):
            signed_player_routes.dispatch(handler, dict(payload, adv_part_id=False))
