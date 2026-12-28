"""Guarded doors on the built-in v63000 exploration route."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests.test_board_events import BoardEventCase


class GuardedRoute(BoardEventCase):
    def reach_guard(self):
        self.quest_step(36, 100, 13)
        self.quest_step(36, 99, 29, is_symbol_encount=True)

    def test_victory_preserves_fractional_hp_after_reentry_and_movement(self):
        self.act("quest_init")
        self.quest_step(36, 100, 13)
        self.first_guard()
        self.clear(62004)
        result = dict(quest_id=1, is_symbol_encount=True, obj_type=29, set_hp_rate=1/32)
        points = self.act("quest_user_update_for_result", **result)
        self.act("quest_init")
        self.assertEqual(self.act("quest")["quest_player"]["hp_rate"], 1/32)
        self.quest_step(36, 100)
        self.assertEqual(self.act("quest_user_update_for_result", **result), points)
        self.assertEqual(self.act("quest")["quest_player"]["hp_rate"], 1/32)
        self.assertEqual(self.act("quest", "8")["quest_player"]["hp_rate"], 1.0)
        self.act("quest_event_start", help_user_id=-1, cam_mode=True, em_quest_id=1, ene_encount_table_id=1)
        self.act("quest_user_update_for_lose", quest_id=1)
        self.act("quest_init")
        recovered = self.act("quest")["quest_player"]
        self.assertEqual((recovered["pos_id_x"], recovered["pos_id_y"], recovered["hp_rate"]), (36, 101, 1.0))

    def test_cancel_walks_back_from_the_locked_door_without_spending_or_scoring(self):
        self.reach_guard()
        self.defeat_guard()
        state = self.act("quest")
        move = dict(quest_id=1, map_id=1)
        self.assertEqual(self.act("quest_user_move", **move, is_return=False)["remaining_step_num"], 2)
        self.assertEqual(self.act("quest_user_move", **move, is_return=True)["remaining_step_num"], 3)
        # 6.3.0 reports the uncommitted door as the old position after MoveReturn.
        cancel = dict(**move, old_pos_id_x=35, old_pos_id_y=99, pos_id_x=36, pos_id_y=99,
                      search_point_id_list="[]", obj_type=-1, param1=0, set_hp_rate=1.0,
                      is_symbol_encount=False, is_warp=False, friendStepItemIdList="[]",
                      friendStepItemNumList="[]")
        for _ in range(2):
            response = self.act("quest_user_update", **cancel)
            self.assertEqual(response, {"is_outside_period": False, "is_reward_get": False, "reward_param": []})
        for invalid in (dict(old_pos_id_x=37), dict(search_point_id_list="[1]"), dict(obj_type=8)):
            self.act("quest_user_update", **(cancel | invalid), expected=2502)
        self.assertEqual(self.act("quest"), state)
        self.assertTrue(self.act("quest_open_door", **move, pos_id_x=35, pos_id_y=99, obj_type=8)["is_open"])
        self.act("quest_user_update", **cancel, expected=2502)

    def defeat_guard(self):
        self.act("quest_event_start_symbol_encount", help_user_id=-1, cam_mode=True, em_quest_id=1,
                 map_id=1, pos_id_x=36, pos_id_y=99, obj_type=29)
        self.clear(62004)
        self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=True,
                 obj_type=29, set_hp_rate=1.0)

    def test_door_retry_keeps_the_original_result_until_movement(self):
        self.reach_guard()
        self.defeat_guard()
        self.act("quest_init")
        self.assertEqual(self.act("quest")["quest_player"]["key_num_array"][0], 1)
        self.act("quest_user_move", quest_id=1, map_id=1, is_return=False)
        gate = dict(quest_id=1, map_id=1, pos_id_x=35, pos_id_y=99, obj_type=8,
                    helper_id=-1, help_chara_id=0, help_chara_awake=0)
        ready = Barrier(2, timeout=10)

        def open_gate(_):
            ready.wait()
            return self.act("quest_open_door", **gate)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(open_gate, range(2))
        self.assertTrue(first["is_open"])
        self.assertEqual(second, first)
        for changed in (dict(pos_id_x=37), dict(obj_type=9), dict(help_chara_id=3), dict(map_id=2)):
            self.act("quest_open_door", **(gate | changed), expected=2502)
        self.assertEqual(self.act("quest_open_door", **gate), first)
        self.act("quest_user_update", quest_id=1, map_id=1, pos_id_x=35, pos_id_y=99,
                 old_pos_id_x=36, old_pos_id_y=99, search_point_id_list="[1,7]", obj_type=8,
                 param1=0, set_hp_rate=1.0, is_symbol_encount=False, is_warp=False,
                 friendStepItemIdList="[]", friendStepItemNumList="[]")
        self.act("quest_open_door", **gate, expected=2502)
        player = self.act("quest")["quest_player"]
        self.assertEqual((player["key_num_array"][0], player["remaining_step_num"]), (0, 2))

    def test_disconnected_before_start_cannot_unlock_with_guard_still_present(self):
        self.reach_guard()
        self.act("quest_init")
        before = self.act("quest")["quest_player"]
        reply = self.act("quest_open_door", quest_id=1, map_id=1, pos_id_x=35, pos_id_y=99, obj_type=8)
        self.assertFalse(reply["is_open"])
        self.assertEqual(self.act("quest")["quest_player"], before)
        self.assertEqual(before["key_num_array"][0], 1)
        self.assertEqual(self.act("quest_init")["map_id"], 1)
        self.defeat_guard()
        self.assertEqual(self.act("quest_init")["map_id"], 1)
        self.assertEqual(self.act("quest")["quest_player"]["key_num_array"][0], 1)
        self.assertTrue(self.act("quest_open_door", quest_id=1, map_id=1, pos_id_x=35, pos_id_y=99,
                                 obj_type=8)["is_open"])
        self.assertEqual(self.act("quest_init")["map_id"], 1)
        self.assertEqual(self.act("quest")["quest_player"]["key_num_array"][0], 0)
        self.quest_step(35, 99)
        self.assertEqual(self.act("quest_init")["map_id"], 1)
        before_money = self.money()
        self.quest_step(34, 99, 19)
        self.assertEqual(self.money(), before_money + 20)
        self.assertEqual(self.act("quest_init")["map_id"], 2)
