import json
import unittest

from tests import player_fixtures
import database.player
from tests.fixtures import publish_story
from game import story_progress
from . import test_simulated_routes


class StoryLookupTests(unittest.TestCase):
    post = test_simulated_routes.SimulationTests.post

    def setUp(self):
        test_simulated_routes.SimulationTests.setUp(self)
        self.path = self.db.runtime / "story_v63000.json"
        self.response = dict(advPartId=83, area_id=11, top_event_id=0, start_event_id=202,
                             end_event_id=205, home_event_id=0)
        self.row = dict(stage_info=dict(stage_id=77, stage_name="stage", adv_part_id=21),
                        area_info=dict(area_id=11, area_name="area", num_battle=1, area_consumption=1),
                        response=self.response, requires=[[1, 2]], completion=[[83, 2]], home_stock=False)

    def write(self, parts, characters):
        self.path.write_text(json.dumps(dict(parts=parts, characters=characters)), encoding="utf-8")
        publish_story(self.db, self.path)

    def test_no_inferred_events_or_progress(self):
        from tools import story_data
        self.assertEqual(story_data.read(self.path), ({}, {}))
        self.write([self.row], [])
        player_fixtures.mark_tutorial_complete(self.db, "1")
        request = "request_adv_part_data"
        self.post(request, adv_part_id=21, area_id=11, http=404)
        database.player.record_story_played(self.db, "1", 1, 2)
        self.assertEqual(self.post(request, adv_part_id=21, area_id=11), self.response)
        self.assertEqual(self.post(request, adv_part_id=83, area_id=-1), self.response)
        self.post(request, adv_part_id=83, area_id=12, http=404)
        self.post(request, adv_part_id=83, area_id=True, http=400)
        self.assertFalse(story_progress.completed(self.row, {(83, 1)}))
        self.assertTrue(story_progress.completed(self.row, {(83, 2)}))
        self.assertEqual(database.player.played_story_events(self.db, "1"), [(1, 2)])

    def test_schedule_without_any_event_cannot_return_success(self):
        self.response.update(start_event_id=0, end_event_id=0)
        self.row["requires"] = []
        self.write([self.row], [])
        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.post("request_adv_part_data", adv_part_id=21, area_id=11, http=404)
        self.post("request_adv_part_data", adv_part_id=83, area_id=-1, http=404)

    def test_explicit_stage_zero_takes_priority_over_training(self):
        self.row["stage_info"]["adv_part_id"] = 0
        self.row["area_info"]["area_id"] = self.response["area_id"] = 1
        self.row["requires"] = []
        self.write([self.row], [])
        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.assertEqual(self.post("request_adv_part_data", adv_part_id=0, area_id=1), self.response)

    def test_story_actor_indices_are_round_tripped_without_changing_inventory(self):
        actor = dict(chara_id_list="[41,32001]", nameList=["speaker", "npc"],
                     modelIdList=[72, 40], rarityList=[1, 0])
        original = self.catalog[41]["model_id"]
        self.write([], [actor])
        answer = self.post("request_chara_name_model_id_list", chara_id_list="[32001,41,32001]")
        self.assertEqual(answer, dict(nameList=["npc", "speaker", "npc"],
                                      modelIdList=[40, 72, 40], rarityList=[0, 1, 0]))
        self.assertEqual(self.catalog[41]["model_id"], original)
        self.assertNotIn(32001, self.catalog)

    def test_acquired_character_requires_explicit_stage_link_and_access(self):
        route = "request_adv_part_chara_get"
        player_fixtures.mark_tutorial_complete(self.db, "1")
        empty = dict(isAdvPartGet=False, stageNameList=[], charaNameList=[])
        request = dict(chara_id_list="[73,41,41]")
        self.assertEqual(self.post(route, **request), empty)
        self.row["stage_info"]["get_item_id"] = 41
        self.row["requires"] = []
        self.write([self.row], [])
        self.assertEqual(self.post(route, **request), empty)
        self.row["acquired_chara_ids"] = [73, 41]
        self.row["requires"] = [[1, 2]]
        self.write([self.row], [])
        self.assertEqual(self.post(route, **request), empty)
        database.player.record_story_played(self.db, "1", 1, 2)
        self.assertEqual(self.post(route, **request), dict(
            isAdvPartGet=True, stageNameList=["stage"], charaNameList=[self.catalog[41]["param"]["em_name"]]))
        self.assertEqual(self.post(route, chara_id_list=[73]), empty)
        self.post(route, chara_id_list="[true]", http=400)

    def test_invalid_assignments_do_not_replace_each_other(self):
        for parts, actors in (([self.row, self.row], []), ([dict(self.row, requires=None)], []),
                              ([], [dict(chara_id_list=[1], nameList=[], modelIdList=[], rarityList=[])])):
            with self.assertRaises(LookupError):
                self.write(parts, actors)
