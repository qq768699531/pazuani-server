"""Signed requests with isolated QuestParam fixtures."""
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import database.core
from tests import player_fixtures
from resources import quest_map_assets
from game import wallet
from . import test_simulated_routes
from .test_board_events import BoardEventCase


class MovementRetries(BoardEventCase):
    def preview(self, returning=False):
        self.act("quest_user_move", quest_id=1, map_id=1, is_return=returning)

    def step(self, start, end, kind=-1, param=0, **extra):
        return dict(quest_id=1, map_id=1, old_pos_id_x=36, old_pos_id_y=start,
                    pos_id_x=36, pos_id_y=end, obj_type=kind, param1=param,
                    set_hp_rate=1.0, is_symbol_encount=kind == 29, is_warp=False,
                    help_user_id=-1, help_chara_id=0, help_chara_awake=0,
                    search_point_id_list="[1]", friendStepItemIdList="[]", friendStepItemNumList="[]") | extra

    def test_retry_uses_the_exact_previewed_move_without_charging_twice(self):
        self.act("quest")
        self.preview()
        move = self.step(101, 100, 13, 1, search_point_id_list="[1,5]")
        ready = Barrier(2, timeout=10)

        def collect(_):
            ready.wait()
            return self.act("quest_user_update", **move)

        with ThreadPoolExecutor(2) as pool:
            first, second = pool.map(collect, range(2))
        self.assertEqual(first, second)
        for changed in (dict(param1=True), dict(set_hp_rate=1), dict(help_user_id=0),
                        dict(search_point_id_list="[]"), dict(friendStepItemNumList="[20]")):
            self.act("quest_user_update", **(move | changed), expected=2502)
        self.assertEqual(self.act("quest_user_update", **move), first)
        player = self.act("quest")["quest_player"]
        self.assertEqual((player["key_num_array"][0], player["remaining_step_num"], player["search_point"]),
                         (1, 4, 3))
        self.act("quest_user_update", **move, expected=2502)

    def test_new_preview_and_revisiting_the_same_tile_do_not_replay_an_older_step(self):
        back = self.step(100, 101, 40)
        onward = self.step(101, 100)
        self.act("quest_user_update", **self.step(101, 100, 13, 1))
        self.preview()
        self.act("quest_user_update", **back)
        self.preview()
        self.act("quest_user_update", **back, expected=2502)
        self.act("quest_user_update", **onward)
        self.preview()
        self.act("quest_user_update", **back)
        self.preview(True)
        self.act("quest_user_update", **back, expected=2502)
        self.assertEqual(self.act("quest")["quest_player"]["remaining_step_num"], 1)

    def test_starting_a_guard_battle_expires_the_movement_receipt(self):
        self.quest_step(36, 100, 13)
        self.preview()
        guard = self.step(100, 99, 29, 1)
        result = self.act("quest_user_update", **guard)
        self.assertEqual(self.act("quest_user_update", **guard), result)
        self.act("quest_event_start_symbol_encount", help_user_id=-1, cam_mode=True, em_quest_id=1,
                 map_id=1, pos_id_x=36, pos_id_y=99, obj_type=29)
        self.clear(62004)
        self.act("quest_user_update", **guard, expected=2502)


def publish_quest(db, source):
    from database.core import connect
    from tools.campaign_data import project_quest, store_quest
    with connect(db) as conn, conn:
        store_quest(conn, project_quest(source), source.get("boards"))


class QuestTests(unittest.TestCase):
    post = test_simulated_routes.SimulationTests.post

    def setUp(self):
        test_simulated_routes.SimulationTests.setUp(self)
        for user in ("1", "2"):
            player_fixtures.mark_tutorial_complete(self.db, user)
        clock = patch("game.server_clock.unix_seconds", return_value=1900000000)
        clock.start()
        self.addCleanup(clock.stop)
        grid = quest_map_assets.QuestMap(128, 128, bytes([200, 50, 7, 13]) + bytes([13])*16380,
                                        (7, 13, 50, 200))
        mock_map = patch("game.quest_maps.load_map", return_value=grid)
        self.load_map = mock_map.start()
        self.addCleanup(mock_map.stop)
        self.param = dict(map_id=50, quest_id=31, start_pos_id_x=1, start_pos_id_y=1,
                          is_outside_period=False, end_time=2000000000,
                          quest_player=dict(pos_id_x=1, pos_id_y=1, hp_rate=1.0, remaining_step_num=12,
                                            user_name="source", search_point=2, movable_flag_array=[3],
                                            damage_reduce_rate_array=[0, 0], key_num_array=[0]*5,
                                            encount_adjust_rate=0, auto_recover_rate=0),
                          quest_map_mass=[dict(mass_type=k, image_no=img, move_flag=flag,
                                               damage_value=0, ene_encount_rate=0, ene_encount_table_id=0)
                                          for k, img, flag in ((7, 7, 5), (13, 13, 0), (50, 12, 3), (200, 1, 0))],
                          quest_map_obj=[dict(type=40, map_id=50, pos_id_x=1, pos_id_y=1, name="start",
                                              uid=1, icon_id=0, param1=0, param2=0, param3=0, param4=0, param5=0)],
                          quest_search_point=[dict(search_point_id=1, get_point=3)])

        self.initial = self.param["quest_player"].copy()

    def write(self):
        source = {"quest": self.param, "initial_player": self.initial, "boards": {"7": "board"}}
        publish_quest(self.db, source)

    def test_only_stranded_player_can_warp_back_without_spending_or_awarding(self):
        self.write()
        ids = dict(map_id=50, quest_id=31)
        for y in (2, 3):
            self.post("request_quest_user_update", **ids, old_pos_id_x=1, old_pos_id_y=y-1,
                      pos_id_x=1, pos_id_y=y, obj_type=-1, param1=0, is_warp=False)
        warp = dict(ids, old_pos_id_x=1, old_pos_id_y=3, pos_id_x=1, pos_id_y=1,
                    obj_type=-1, param1=0, is_warp=True, is_symbol_encount=False)
        self.post("request_quest_user_update", **warp, expected=2502)
        # A changed movement permission leaves all adjacent terrain impassable.
        self.param["quest_map_mass"][1]["move_flag"] = 9
        self.write()
        self.post("request_quest_user_update", **dict(warp, pos_id_x=2), expected=2502)
        self.assertEqual(self.post("request_quest_user_move", **ids, is_return=True)["remaining_step_num"], 10)
        self.assertFalse(self.post("request_quest_user_update", **warp)["is_reward_get"])
        self.post("request_quest_user_update", **warp, expected=2502)
        player = self.post("request_quest")["quest_player"]
        self.assertEqual((player["pos_id_y"], player["remaining_step_num"], player["search_point"]), (1, 10, 8))

    def test_imported_map_without_greeting_rules_keeps_map_and_inbox_available(self):
        self.write()
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        self.post("request_quest", "2")
        page = self.post("request_quest")
        self.assertEqual((page["map_id"], page["quest_friend"], page["friend_step_param"]), (50, [], []))
        self.assertEqual(page["quest_present_num"], 0)

    def test_ground_items_use_map_amounts_and_are_consumed_once(self):
        self.initial["hp_rate"] = 0.65
        self.param["quest_search_point"].append(dict(search_point_id=5, get_point=7))
        start, = self.param["quest_map_obj"]
        self.param["quest_map_obj"].extend([
            dict(start, type=23, pos_id_x=2, uid=2, param1=20),
            dict(start, type=20, pos_id_y=2, uid=3, param1=4),
            dict(start, type=23, pos_id_y=3, uid=4, param1=30),
        ])
        self.write()
        before = wallet.balance(self.db, "1")
        self.post("request_quest_init")

        def walk(x, y, nx, ny, kind, expected=0):
            self.post("request_quest_user_update", quest_id=31, map_id=50, old_pos_id_x=x, old_pos_id_y=y,
                      pos_id_x=nx, pos_id_y=ny, obj_type=kind, param1=999, set_hp_rate=1.0,
                      search_point_id_list="[1,5]", expected=expected)
            return self.post("request_quest")["quest_player"]

        first = walk(1, 1, 2, 1, 23)
        self.assertEqual((first["hp_rate"], first["search_point"]), (0.85, 12))
        walk(2, 1, 1, 1, 40)
        walk(1, 1, 1, 2, 20)
        walk(1, 1, 1, 2, 20, expected=2502)
        self.assertEqual(walk(1, 2, 1, 3, 23)["hp_rate"], 1.0)
        self.assertEqual(walk(1, 3, 1, 2, 0)["search_point"], 38)
        self.assertEqual(wallet.balance(self.db, "1"), dict(before, anitama=before["anitama"] + 4))
        self.assertEqual(self.post("request_quest")["quest_map_obj"], [start])
        self.assertEqual(len(self.post("request_quest", "2")["quest_map_obj"]), 4)

    def test_map_replacement_during_helper_selection_requires_new_initialization(self):
        self.write()
        self.assertEqual(self.post("request_quest_init")["map_id"], 50)
        self.param["map_id"] = 49
        self.param["quest_map_obj"][0]["map_id"] = 49
        self.write()
        helper = dict(helper_id=-1, help_chara_id=0, help_chara_awake=0)
        self.assertEqual(self.post("request_quest_init", "2")["map_id"], 49)
        self.assertEqual(self.post("request_quest", "2", **helper)["map_id"], 49)
        self.post("request_quest", **helper, expected=2502)
        self.assertEqual(self.post("request_quest_init")["map_id"], 49)
        view = self.post("request_quest", **helper)
        self.assertEqual((view["map_id"], view["quest_player"]["remaining_step_num"]), (49, 12))

    def test_explicit_map_and_moves(self):
        self.write()
        before = wallet.balance(self.db, "1")
        self.assertEqual(self.post("request_quest_init"), dict(map_id=50, is_outside_period=False))
        view = self.post("request_quest")
        self.load_map.assert_called_with(50, self.db.assets)
        self.assertEqual(view["quest_map_mass"], self.param["quest_map_mass"])
        self.assertNotEqual(view["quest_player"]["user_name"], "source")
        ids = dict(map_id=50, quest_id=31)
        self.assertEqual(self.post("request_quest_user_move", **ids)["remaining_step_num"], 11)
        update = dict(ids, old_pos_id_x=1, old_pos_id_y=1, pos_id_x=2, pos_id_y=1)
        for field, value in (("map_id", 1), ("quest_id", 1), ("pos_id_x", 0), ("pos_id_x", 3)):
            self.post("request_quest_user_update", **{**update, field: value}, expected=2502)
        self.post("request_quest_user_update", **update)
        self.post("request_quest_user_update", **update, expected=2502)
        self.post("request_quest_user_update", **dict(update, old_pos_id_x=2, pos_id_x=3), expected=2502)
        player = self.post("request_quest")["quest_player"]
        self.assertEqual((player["pos_id_x"], player["remaining_step_num"], player["search_point"]), (2, 11, 5))
        self.assertEqual(self.post("request_quest", "2")["quest_player"]["pos_id_x"], 1)
        self.assertEqual(wallet.balance(self.db, "1"), before)

    def test_do_not_replay_captured_account(self):
        self.param.update(unknown="private", quest_present=["private"], quest_friend=["private"])
        self.param["quest_player"].update(user_id="private", pos_id_x=7, search_point=5000,
                                          remaining_step_num=999, equip={"secret": "private"})
        self.param["quest_map_obj"].append(dict(self.param["quest_map_obj"][0], type=1, name="private"))
        self.param["quest_map_mass"][0]["secret"] = "private"
        with self.assertRaisesRegex(ValueError, "initial_player"):
            publish_quest(self.db, self.param)
        from tools.campaign_data import import_schedule
        with patch("resources.quest_map_assets.load_map", self.load_map):
            import_schedule(self.db, "quest", {"quest": self.param, "initial_player": self.initial}, apply=True)
        result = self.post("request_quest")
        self.assertNotIn("private", json.dumps(result))
        with database.core.connect(self.db) as conn:
            self.assertNotIn("private", conn.execute("SELECT map_data FROM quest_map_override").fetchone()[0])
        player = result["quest_player"]
        self.assertEqual((player["pos_id_x"], player["search_point"], player["remaining_step_num"]), (1, 2, 12))
        self.initial["pos_id_x"] = 7
        self.write()
        self.post("request_quest_init", expected=2502)

    def test_period_end_blocks_progress(self):
        self.write()
        self.assertEqual(self.post("request_quest_board", board_id=7), {"text": "board"})
        for end_time in (1900000000, 1899999999):
            self.param["end_time"] = end_time
            self.write()
            self.assertTrue(self.post("request_quest_init")["is_outside_period"])
            self.assertTrue(self.post("request_quest")["is_outside_period"])
            self.post("request_quest_user_move", expected=2502)
            self.post("request_quest_user_update", old_pos_id_x=1, old_pos_id_y=1,
                      pos_id_x=2, pos_id_y=1, expected=2502)
            self.post("request_quest_board", board_id=7, expected=2502)
            self.assertEqual(self.post("request_quest")["quest_player"]["pos_id_x"], 1)

    def test_protocol_snapshot_cannot_supply_project_rewards_or_steps(self):
        source = dict(quest=self.param, initial_player=self.initial, money=100000, milestone=1, charge=1000)
        publish_quest(self.db, source)
        before = wallet.balance(self.db, "1")
        self.post("request_quest_user_update", map_id=50, quest_id=31, old_pos_id_x=1,
                  old_pos_id_y=1, pos_id_x=2, pos_id_y=1)
        self.assertEqual(wallet.balance(self.db, "1"), before)
        self.post("request_quest_charge", quest_id=31, expected=2502)

    def test_reject_missing_image_or_mass(self):
        self.load_map.side_effect = LookupError("missing bundled map")
        self.post("request_quest_init", expected=2502)
        self.load_map.side_effect = None
        self.param["quest_map_mass"][-1]["image_no"] = 200
        self.write()
        self.post("request_quest", expected=2502)
        self.param["quest_map_mass"].pop()
        self.write()
        self.post("request_quest", expected=2502)
