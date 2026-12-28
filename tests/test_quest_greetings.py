"""6.3.0 CHECK_FRIEND after a real signed exploration move."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests.test_board_events import BoardEventCase


class QuestGreetingTests(BoardEventCase):
    def setUp(self):
        super().setUp()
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
                         [dict(uid=1, num=20, name="20両", isMoney=True, isAnitama=False)])
        # The client still sees the old coordinates until its next map load.
        self.move("8", 100, 101, 0)
        before = self.money()
        self.move("7", 101, 100, 13, "[1]", "[20]")
        self.assertEqual(self.money(), before + 20)
        self.move("7", 100, 101, 0)
        self.move("7", 101, 100, 0, "[1]", "[20]", expected=2502)
        state = self.act("quest")["quest_player"]
        self.assertEqual((state["remaining_step_num"], state["key_num_array"][0], state["search_point"]), (3, 1, 6))
        self.assertEqual(self.money(), before + 20)

    def test_wrong_position_id_count_or_amount_cannot_issue_a_greeting(self):
        self.act("quest", "8")
        self.act("quest")
        before = self.money()
        self.move("7", 101, 100, 13, "[1]", "[20]", expected=2502)
        self.move("7", 101, 100, 13)
        for ids, amounts in (("[2]", "[20]"), ("[1]", "[200]"), ("[1,1]", "[20,20]"),
                             ("[true]", "[20]"), ("[1]", "[]"), ("[1]", "invalid")):
            self.move("7", 100, 101, 0, ids, amounts, expected=2502)
        self.assertEqual(self.money(), before)
        self.move("7", 100, 101, 0, "[1]", "[20]")
        self.assertEqual(self.money(), before + 20)
