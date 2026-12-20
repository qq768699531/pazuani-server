import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import character_inventory
import database.player
import service
import signed_player_routes
import signed_story_routes
import story_gifts
from signed_result import RESPONDED
from . import fixtures, test_character_definitions


class StoryPlaybackTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = fixtures.two_databases(temp.name)
        database.player.initialize_saves(self.db)
        character_inventory.initialize(self.db)
        story_gifts.initialize(self.db)
        for user in ("1", "2"):
            character_inventory.acquire_starter(
                self.db, user, 0, 41, test_character_definitions.catalog())
            database.player.mark_tutorial_complete(self.db, user)
        self.server = SimpleNamespace(db=self.db, story_gift_catalog={},
                                      tutorial_definitions={0: test_character_definitions.tutorial_rows()[0]})
        self.path = self.db.definitions.with_name("story_v63000.json")
        rows = []
        for part, area, home in ((101, 11, 105), (103, 12, 106)):
            rows.append(dict(
                stage_info=dict(stage_id=8, stage_name="stage", adv_part_id=5),
                area_info=dict(area_id=area, area_name="area", num_battle=1, area_consumption=1),
                response=dict(advPartId=part, area_id=area, top_event_id=0, start_event_id=part,
                              end_event_id=part + 1, home_event_id=home),
                home_stock=part == 101, requires=[] if part == 101 else [[101, 2]], completion=[]))
        self.path.write_text(json.dumps(dict(parts=rows, characters=[])), encoding="utf-8")

    def request(self, path, part=101, kind=1, *, user="1", status=200, **extra):
        handler = SimpleNamespace(path=path, server=self.server, respond=mock.Mock())
        route = (signed_player_routes if path in (service.ADV_STOCK_HOME_PATH, service.ADV_PART_PATH)
                 else signed_story_routes)
        data = route.dispatch(handler, dict(user_id=user, session_id="s", device_id="d",
                                            adv_part_id=part, event_type=kind, **extra))
        if status == 200:
            handler.respond.assert_not_called()
        else:
            self.assertIs(data, RESPONDED)
            self.assertEqual(handler.respond.call_args.args[0], status)
        return data

    def test_receipts_require_unlock_and_preserve_replay(self):
        play = service.ADV_PLAY_FLAG_PATH
        self.request(play, 103, status=404)
        self.request(play, kind=0, status=404)
        self.assertEqual(database.player.played_story_events(self.db, "1"), [])
        for _ in range(2):
            self.assertIsNone(self.request(play, kind=2))
            self.assertIsNone(self.request(play, 103))
            self.assertEqual(self.request(service.ADV_PART_PATH, area_id=-1)["start_event_id"], 101)
        self.assertEqual(sorted(database.player.played_story_events(self.db, "1")), [(101, 2), (103, 1)])

    def test_home_queue_consumed_only_by_home_receipt(self):
        play, home = service.ADV_PLAY_FLAG_PATH, service.ADV_STOCK_HOME_PATH
        self.assertEqual(self.request(home)["advPartIdList"], [101])
        self.request(play, kind=2)
        self.assertEqual(self.request(home)["advPartIdList"], [101])
        for _ in range(2):
            self.assertIsNone(self.request(play, 101, 3))
            self.assertEqual(self.request(home)["advPartIdList"], [])
            self.assertEqual(self.request(service.ADV_PART_PATH, 101, area_id=-1)["home_event_id"], 105)
        self.assertEqual(self.request(home, user="2")["advPartIdList"], [101])

    def test_absent_schedule_does_not_produce_events(self):
        self.path.write_text('{"parts":[],"characters":[]}', encoding="utf-8")
        self.assertEqual(self.request(service.ADV_STOCK_HOME_PATH)["advPartIdList"], [])
        self.request(service.ADV_PLAY_FLAG_PATH, status=404)
        self.request(service.ADV_PRESENT_LIST_PATH, status=404)
        self.assertEqual(database.player.played_story_events(self.db, "1"), [])

    def test_empty_gift_list_and_locked_gift(self):
        self.assertEqual(self.request(service.ADV_PRESENT_LIST_PATH), {"advPartPresentList": []})
        self.server.story_gift_catalog[(103, 1, 42)] = {}
        self.request(service.ADV_PRESENT_LIST_PATH, 103, status=404)
        self.request(service.ADV_PRESENT_CLAIM_PATH, 103, presentParam='{"id":42}', status=404)
        self.assertEqual(database.player.played_story_events(self.db, "1"), [])
