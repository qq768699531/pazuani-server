"""Signed ground pickups in a configured map with two independent saves."""
import unittest
from unittest.mock import patch

from tests import test_quest_maps


class GroundRewards(unittest.TestCase):
    setUp = test_quest_maps.QuestTests.setUp
    write = test_quest_maps.QuestTests.write
    post = test_quest_maps.QuestTests.post

    def walk(self, y, target, kind, expected=0):
        self.post("request_quest_user_update", quest_id=31, map_id=50, old_pos_id_x=1, old_pos_id_y=y,
                  pos_id_x=1, pos_id_y=target, obj_type=kind, param1=999, set_hp_rate=1.0,
                  search_point_id_list="[1,5]", expected=expected)

    def test_boosted_pickup_matches_preview_inventory_and_retry(self):
        start, = self.param["quest_map_obj"]
        self.param["quest_map_obj"].append(dict(start, type=22, pos_id_y=2, uid=2, param1=5))
        self.param["quest_search_point"].append(dict(search_point_id=5, get_point=7))
        self.write()
        self.post("request_quest_init")
        party = [(116, dict(em_cnatname="ブースト・神符LV5"), {})]
        with patch("game.puzzle_rules.party_abilities", return_value=party):
            for _ in range(2):
                self.assertEqual(self.post("request_quest")["quest_map_obj"][1]["param1"], 10)
            self.walk(1, 2, 22)
            self.walk(1, 2, 22, expected=2502)
            self.assertEqual(self.post("request_quest")["quest_map_obj"], [start])
        items = self.post("request_user_item")["user_items"]
        self.assertEqual(next(i["num"] for i in items if i["item_id"] == 17), 10)

    def test_raid_tickets_use_configured_quantity_and_cannot_be_picked_twice(self):
        start, = self.param["quest_map_obj"]
        self.param["quest_map_obj"].append(dict(start, type=21, pos_id_y=2, uid=2, param1=3))
        self.param["quest_search_point"].append(dict(search_point_id=5, get_point=7))
        self.write()
        self.post("request_quest_init")
        self.walk(1, 2, 21)
        self.walk(1, 2, 21, expected=2502)
        self.assertEqual(self.post("request_bigboss_list", page_no=1)["itemNum"], 3)

    def test_pickups_credit_only_the_moving_player_and_only_once(self):
        start, = self.param["quest_map_obj"]
        self.param["quest_map_obj"].extend([
            dict(start, type=18, pos_id_y=2, uid=2, param1=17),
            dict(start, type=22, pos_id_y=3, uid=3, param1=11),
        ])
        self.param["quest_search_point"].append(dict(search_point_id=5, get_point=7))
        self.write()
        self.post("request_quest_init")
        self.walk(1, 2, 18)
        self.walk(1, 2, 18, expected=2502)
        self.assertEqual(self.post("request_gacha_param")["friend_p"], 17)
        self.walk(2, 3, 22)
        self.walk(2, 3, 22, expected=2502)
        self.walk(3, 2, 0)
        view = self.post("request_quest")
        self.assertEqual(view["quest_player"]["search_point"], 25)
        self.assertEqual(view["quest_map_obj"], [start])
        items = self.post("request_user_item")["user_items"]
        self.assertEqual(next(i["num"] for i in items if i["item_id"] == 17), 11)
        self.assertEqual(self.post("request_mypage", "2")["friend_p"], 0)
        self.assertEqual(self.post("request_user_item", "2")["user_items"], [])

    def test_friend_limit_and_wonder_overflow_preserve_the_last_valid_landing(self):
        start, = self.param["quest_map_obj"]
        self.param["quest_map_obj"].extend([
            dict(start, type=18, pos_id_y=2, uid=2, param1=100000),
            dict(start, type=22, pos_id_y=3, uid=3, param1=23),
            dict(start, type=22, pos_id_y=4, uid=4, param1=2**31-1),
        ])
        self.param["quest_search_point"].append(dict(search_point_id=5, get_point=7))
        self.write()
        self.post("request_quest_init")
        self.walk(1, 2, 18)
        self.assertEqual(self.post("request_mypage")["friend_p"], 99999)
        self.walk(2, 3, 22)
        before = self.post("request_quest")
        self.walk(3, 4, 22, expected=2502)
        after = self.post("request_quest")
        self.assertEqual(after["quest_player"], before["quest_player"])
        self.assertEqual(after["quest_map_obj"], before["quest_map_obj"])
        items = self.post("request_user_item")["user_items"]
        self.assertEqual(next(i["num"] for i in items if i["item_id"] == 17), 23)
