"""Original MyPageCampaignResponse counters for the two board inboxes."""

import json
from types import SimpleNamespace

from admin import campaigns
from tests import test_board_events, test_quest_campaign


class BoardHomeTests(test_board_events.BoardEventCase):
    roll = test_board_events.BoardEvents.roll
    land = test_board_events.BoardEvents.land
    _battle_at_gate = test_quest_campaign.QuestCampaign._battle_at_gate
    _finish_at_gate = test_quest_campaign.QuestCampaign._finish_at_gate

    def entries(self):
        page = self.act("mypage")
        return page["insessionAwakeEvent"], page["sugoroku_id"], page["quest_id"]

    def test_invalid_guard_material_hides_only_quest_and_rejects_initialization(self):
        server = SimpleNamespace(db=self.db, character_catalog=self.catalog)
        state = campaigns.gifts(server)
        material, = [row for row in state["materials"] if row["id"] == 1001]
        material["icon"] = 1
        campaigns.gifts(server, dict(rows=state["rows"], materials=state["materials"], expected=state["revision"]))
        self.assertEqual(self.entries(), (1, 1, 0))
        self.act("quest_init", expected=2502)

    def test_home_checks_the_map_to_be_entered_without_advancing_the_player(self):
        self._battle_at_gate()
        self._finish_at_gate()
        ice = self.catalog.pop(25)
        self.assertEqual(self.entries(), (1, 1, 0))
        self.act("quest_init", expected=2502)
        self.assertEqual(self.act("quest")["map_id"], 1)
        self.catalog[25] = ice
        recruit = self.catalog.pop(7928)
        self.assertEqual(self.entries(), (1, 1, 0))
        self.act("quest_init", expected=2502)
        self.assertEqual(self.act("quest")["map_id"], 1)
        self.catalog[7928] = recruit
        self.catalog.pop(21)
        self.assertEqual(self.entries(), (0, 1, 1))
        self.catalog.pop(1381)
        self.assertEqual(self.entries(), (0, 0, 1))
        self.assertEqual(self.act("quest")["map_id"], 1)
        self.assertEqual(self.act("quest_init")["map_id"], 2)
        self.assertEqual(self.entries(), (0, 0, 1))

    def counters(self, user="8"):
        campaign = self.act("mypage", user)["campaign"]
        return campaign["quest_present_num"], campaign["sugoroku_present_num"]

    def test_campaign_counters_follow_each_unclaimed_inbox_independently(self):
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)
        self.act("quest", "8")
        self.act("sugoroku", "8")
        self.assertEqual(self.counters(), (0, 0))
        gift = dict(em_item_type=0, em_id=0, em_num=20, em_level=0, em_awake=0)
        self.act("quest")
        self.act("quest_user_add_present", quest_id=1, send_user_id=8, obj_uid=6, **gift)
        self.act("quest_user_add_present", quest_id=1, send_user_id=7, obj_uid=6, **gift)
        self.quest_step(37, 101, 1)
        self.assertEqual(self.counters(), (1, 0))
        self.land(self.roll([4, 4]), 9)
        self.act("sugoroku_user_add_present", sugoroku_id=1, friend_id=8, **gift)
        self.assertEqual(self.counters(), (1, 1))
        self.assertEqual(self.counters("7"), (1, 0))
        for mode, expected in (("quest", (0, 1)), ("sugoroku", (0, 0))):
            item, = self.act(mode, "8")[mode + "_present"]
            self.act(mode + "_user_get_present", "8", uid_list=json.dumps([item["uid"]]))
            self.assertEqual(self.counters(), expected)
