"""Signed 6.3.0 Sugoroku friend landings on separate player saves."""

import json
from unittest.mock import patch

from database import core
from database.activities import Activities
from game import wallet
from tests import test_board_events


class BoardFriendSteps(test_board_events.BoardEventCase):
    roll = test_board_events.BoardEvents.roll
    land = test_board_events.BoardEvents.land

    def add_friend(self):
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)

    def move_friend_to_three(self):
        self.act("sugoroku", "8")
        self.act("sugoroku_event_start", "8", area_id=62003, cam_mode=True, help_user_id=-1, em_sugoroku_id=1)
        self.act("use_bp_sugoroku", "8")
        with patch("game.event_boards.secrets.randbelow", return_value=1):
            self.clear(62003, user="8")
        self.act("sugoroku", "8")
        self.act("sugoroku_user_update", "8", sugoroku_id=1, pos_id=68, mass_id=6,
                 move_cnt=0, add_lap_num=0, friendStepItemIdList="[]")

    @patch("game.event_boards.draw_reward", lambda _: 40)
    def test_friend_piece_presents_one_bonus_in_addition_to_the_square(self):
        self.add_friend()
        self.move_friend_to_three()
        board = self.roll(2)
        friend, = board["sugoroku_friend"]
        self.assertEqual((friend["user_id"], friend["pos_id"]), (8, 68))
        self.assertEqual(board["friend_step_param"],
                         [dict(uid=1, num=50, name="あに玉50個", isAnitama=True, isMoney=False)])
        before, other = self.money(), self.money("8")
        landing = dict(sugoroku_id=1, pos_id=68, mass_id=6, move_cnt=0, add_lap_num=0,
                       friendStepItemIdList=json.dumps([board["friend_step_param"][0]["uid"]]))
        first = self.act("sugoroku_user_update", **landing)
        self.assertEqual(self.act("sugoroku_user_update", **landing), first)
        self.act("sugoroku_user_update", **dict(landing, friendStepItemIdList="[]"), expected=2501)
        self.assertEqual(self.money(), before + 20)
        self.assertEqual(self.money("8"), other)
        self.assertEqual(self.act("sugoroku")["sugoroku_player"]["pos_id"], 68)

    @patch("game.event_boards.draw_reward", lambda _: 40)
    def test_intermediate_start_and_wrong_or_duplicate_uid_never_pay(self):
        self.add_friend()
        self.act("sugoroku", "8")
        with core.transaction(self.db, Activities) as tx:
            tx.put("7", "sugoroku.pos", 48)
        board = self.roll(3)
        self.assertEqual(board["sugoroku_friend"][0]["pos_id"], 26)
        before = wallet.balance(self.db, "7")["anitama"]
        start = dict(sugoroku_id=1, pos_id=26, mass_id=1, move_cnt=1, add_lap_num=1)
        self.act("sugoroku_user_update", **start, friendStepItemIdList="[1]", expected=2501)
        goal = self.act("sugoroku_user_update", **start, friendStepItemIdList="[]")
        self.assertEqual(self.act("sugoroku_user_update", **start, friendStepItemIdList="[]"), goal)
        self.assertEqual(self.act("sugoroku")["sugoroku_player"]["move_cnt"], 1)
        self.assertEqual(wallet.balance(self.db, "7")["anitama"], before)
        self.land(board, 2, expected=2501)
        with patch("game.event_boards.secrets.randbelow", return_value=1):
            self.assertEqual(self.act("sugoroku_dice_throw_again", sugoroku_id=1)["dice_no_table"], [2])
        final = dict(start, pos_id=82, mass_id=6, add_lap_num=0, move_cnt=0)
        for value in ("[1,1]", "[2]", "[true]", "null", [1]):
            self.act("sugoroku_user_update", **final, friendStepItemIdList=value, expected=2501)
        self.act("sugoroku_user_update", **final, friendStepItemIdList="[]")
        self.assertEqual(wallet.balance(self.db, "7")["anitama"], before)

    def test_no_friend_or_wrong_square_cannot_claim_a_friend_step(self):
        self.move_friend_to_three()
        self.assertEqual(self.roll(2)["sugoroku_friend"], [])
        move = dict(sugoroku_id=1, add_lap_num=0, move_cnt=0, pos_id=68, mass_id=6)
        self.act("sugoroku_user_update", **move, friendStepItemIdList="[1]", expected=2501)
        self.add_friend()
        board = self.act("sugoroku")
        self.land(board, 3)
        self.roll(2)
        self.act("sugoroku_user_update", **dict(move, pos_id=81, mass_id=8), friendStepItemIdList="[1]", expected=2501)
        self.land(board, 5)

    @patch("game.event_boards.draw_reward", lambda _: 40)
    def test_reroll_commits_friend_landing_once_even_if_uid_reaches_next_update(self):
        self.add_friend()
        self.act("sugoroku", "8")
        self.act("sugoroku_event_start", "8", area_id=62003, cam_mode=True, help_user_id=-1, em_sugoroku_id=1)
        self.act("use_bp_sugoroku", "8")
        with patch("game.event_boards.secrets.randbelow", return_value=0):
            self.clear(62003, user="8")
            self.act("sugoroku_dice_throw_again", "8", sugoroku_id=1)
        board = self.roll(1)
        self.assertEqual(board["sugoroku_friend"][0]["pos_id"], 40)
        before = wallet.balance(self.db, "7")["anitama"]
        with patch("game.event_boards.secrets.randbelow", return_value=0):
            again = self.act("sugoroku_dice_throw_again", sugoroku_id=1)
        self.assertEqual(self.act("sugoroku_dice_throw_again", sugoroku_id=1), again)
        self.assertEqual(wallet.balance(self.db, "7")["anitama"], before + 50)
        self.act("sugoroku_user_update", sugoroku_id=1, pos_id=68, mass_id=6,
                 move_cnt=0, add_lap_num=0, friendStepItemIdList="[1]")
        self.assertEqual(wallet.balance(self.db, "7")["anitama"], before + 50)
