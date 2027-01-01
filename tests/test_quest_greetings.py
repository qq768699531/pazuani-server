"""6.3.0 CHECK_FRIEND after a real signed exploration move."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from tests.test_board_events import BoardEventCase


class QuestGreetingTests(BoardEventCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch("secrets.choice", side_effect=lambda options: options[0]))
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)

    def test_friends_can_refresh_each_others_map_at_the_same_time(self):
        for mode, borrow in (("quest", False), ("sugoroku", False), ("quest", True)):
            with self.subTest(mode=mode, borrow=borrow):
                self.act(mode, "7")
                self.act(mode, "8")
                if borrow:
                    for player in ("7", "8"):
                        self.act("quest_user_move", player, quest_id=1, map_id=1, is_return=False)
                ready = Barrier(2, timeout=10)

                def refresh(user):
                    ready.wait()
                    ally = dict(helper_id=8 if user == "7" else 7, help_chara_id=1, help_chara_awake=0) if borrow else {}
                    view = self.act(mode, user, **ally)
                    friend, = view[mode + "_friend"]
                    return friend["user_id"], view["friend_step_param"][0]["uid"]

                with ThreadPoolExecutor(max_workers=2) as pool:
                    self.assertEqual(list(pool.map(refresh, ("7", "8"))), [(8, 1), (7, 1)])

    def move(self, user, start, dest, kind, ids="[]", amounts="[]", expected=0):
        return self.act("quest_user_update", user, quest_id=1, map_id=1, old_pos_id_x=36, old_pos_id_y=start,
                        pos_id_x=36, pos_id_y=dest, obj_type=kind, param1=0, set_hp_rate=1.0,
                        search_point_id_list="[1,10,5]" if ids != "[]" else "[1]",
                        friendStepItemIdList=ids, friendStepItemNumList=amounts, expected=expected)

    def test_stepping_on_a_displayed_friend_grants_once_and_keeps_the_key(self):
        self.act("quest", "8")
        self.move("8", 101, 100, 13)
        page = self.act("quest")
        friend, = page["quest_friend"]
        self.assertEqual((friend["pos_id_x"], friend["pos_id_y"]), (36, 100))
        self.assertEqual(page["friend_step_param"],
                         [dict(uid=1, num=1000, name="1000両", isMoney=True, isAnitama=False)])
        # The client still sees the old coordinates until its next map load.
        self.move("8", 100, 101, 0)
        before = self.money()
        self.move("7", 101, 100, 13, "[1]", "[1000]")
        self.assertEqual(self.money(), before + 1000)
        self.move("7", 100, 101, 0)
        self.move("7", 101, 100, 0, "[1]", "[1000]", expected=2502)
        state = self.act("quest")["quest_player"]
        self.assertEqual((state["remaining_step_num"], state["key_num_array"][0], state["search_point"]), (3, 1, 6))
        self.assertEqual(self.money(), before + 1000)

    def test_wrong_position_id_count_or_amount_cannot_issue_a_greeting(self):
        self.act("quest", "8")
        self.act("quest")
        before = self.money()
        self.move("7", 101, 100, 13, "[1]", "[1000]", expected=2502)
        self.move("7", 101, 100, 13)
        for ids, amounts in (("[2]", "[1000]"), ("[1]", "[200]"), ("[1,1]", "[20,20]"),
                             ("[true]", "[1000]"), ("[1]", "[]"), ("[1]", "invalid")):
            self.move("7", 100, 101, 0, ids, amounts, expected=2502)
        self.assertEqual(self.money(), before)
        self.move("7", 100, 101, 0, "[1]", "[1000]")
        self.assertEqual(self.money(), before + 1000)

    def test_reloading_does_not_reset_greeting_but_finishing_a_battle_does(self):
        self.act("quest", "8")
        self.move("8", 101, 100, 13)
        self.act("quest")
        self.move("7", 101, 100, 13, "[1]", "[1000]")
        self.act("quest_init")
        self.assertEqual(self.act("quest")["quest_friend"], [])
        self.first_guard()
        self.clear(62004)
        self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=True,
                 obj_type=29, set_hp_rate=1.0)
        self.act("quest_init")
        self.assertEqual(len(self.act("quest")["quest_friend"]), 1)
        self.move("7", 99, 100, 0, "[1]", "[1000]")
        self.assertEqual(self.act("quest")["quest_friend"], [])

    def test_door_return_and_reload_cannot_farm_a_friend_between_battles(self):
        self.act("quest", "8")
        self.move("8", 101, 100, 13)
        self.act("quest")
        self.act("quest_charge", quest_id=1)
        self.act("use_bp_quest")
        self.move("7", 101, 100, 13)
        self.first_guard()
        self.clear(62004)
        self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=True, obj_type=29, set_hp_rate=1.0)
        self.act("quest_init")
        self.act("quest")
        before = self.money()
        self.move("7", 99, 100, 0, "[1]", "[1000]")
        self.move("7", 100, 99, 0)
        move = dict(quest_id=1, map_id=1)
        self.act("quest_user_move", **move, is_return=False)
        for _ in range(2):
            self.assertEqual(self.act("quest_user_move", **move, is_return=True)["remaining_step_num"], 5)
        self.act("quest_user_update", **move, old_pos_id_x=35, old_pos_id_y=99, pos_id_x=36, pos_id_y=99,
                 search_point_id_list="[]", obj_type=-1, param1=0, set_hp_rate=1.0,
                 is_symbol_encount=False, is_warp=False, friendStepItemIdList="[]", friendStepItemNumList="[]")
        self.act("quest_init")
        self.assertEqual(self.act("quest")["quest_friend"], [])
        self.move("7", 99, 100, 0, "[1]", "[1000]", expected=2502)
        self.assertEqual(self.money(), before + 1000)
        self.move("7", 99, 100, 0)
        self.act("quest_event_start", em_quest_id=1, help_user_id=-1, cam_mode=True, ene_encount_table_id=1)
        self.clear(62004)
        self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=False, set_hp_rate=1.0)
        with patch("secrets.choice", side_effect=lambda options: options[-1]):
            page = self.act("quest")
        self.assertEqual(len(page["quest_friend"]), 1)
        self.assertEqual(page["friend_step_param"][0]["num"], 10000)
        self.assertEqual(self.act("quest")["friend_step_param"], page["friend_step_param"])
