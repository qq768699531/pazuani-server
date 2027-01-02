"""起点后的第六步。通过礼包发布入口和签名请求验证活动边界。"""
from types import SimpleNamespace
from unittest.mock import patch

from admin import campaigns
from database import core
from database.activities import Activities
from game import server_clock
from tests import test_board_events


class SeasonalBoard(test_board_events.BoardEventCase):
    roll = test_board_events.BoardEvents.roll
    land = test_board_events.BoardEvents.land

    def schedule(self, *rows):
        server = SimpleNamespace(db=self.db, character_catalog=self.catalog)
        state = campaigns.gifts(server)
        return campaigns.gifts(server, dict(rows=list(rows), materials=state["materials"], expected=state["revision"]))

    def event(self, char=4, start=0, end=3600):
        now = server_clock.unix_seconds()
        return dict(id="", title="限定", msg="", kind="sugoroku", starts=now + start, ends=now + end, days=0,
                    rewards=[dict(kind="character", id=char, level=1, amount=1)])

    def test_no_campaign_sends_only_one_friend_present(self):
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)
        self.act("sugoroku", "8")
        board = self.roll(6)
        cell = board["map_param"][6]
        self.assertEqual((cell["pos_id"], cell["effect_id"], cell["effect_param3"]), (79, 10, 3))
        self.assertEqual([c["effect_id"] for c in board["map_param"][1:8]], [7, 6, 6, 8, 6, 10, 9])
        self.act("sugoroku_user_update", sugoroku_id=1, pos_id=79, mass_id=6, add_lap_num=0,
                 move_cnt=0, friendStepItemIdList="[]", expected=2501)
        send = dict(sugoroku_id=1, friend_id=8, em_item_type=3, em_id=17, em_num=3, em_level=0, em_awake=0)
        self.land(board, 7)
        self.act("sugoroku_user_add_present", **send)
        self.land(board, 7)
        self.act("sugoroku_user_add_present", expected=2501, **send)
        gift, = self.act("sugoroku", "8")["sugoroku_present"]
        self.assertEqual((gift["name"], gift["num"], gift["icon_id"], gift["isMoney"]),
                         ("不可思議な神符", 3, 140, False))
        from game.player import usable_item_count
        with core.transaction(self.db, Activities) as tx:
            before = usable_item_count(tx, "8", 17)
        self.act("sugoroku_user_get_present", "8", uid_list=str([gift["uid"]]))
        self.act("sugoroku_user_get_present", "8", uid_list=str([gift["uid"]]), expected=2501)
        with core.transaction(self.db, Activities) as tx:
            self.assertEqual(usable_item_count(tx, "8", 17), before + 3)
        self.assertEqual(len(self.act("stock")["stock_array"]), 1)

    def test_schedule_boundaries_and_no_login_or_replay_grant(self):
        now = server_clock.unix_seconds()
        with patch("game.server_clock.unix_seconds", return_value=now) as clock:
            self.schedule(self.event(2, 10, 20), self.event(3, 20, 30))
            self.assertEqual(self.act("sugoroku")["map_param"][6]["effect_id"], 10)
            clock.return_value = now + 10
            self.assertEqual(self.act("gift_param_list")["allGiftList"], [])
            board = self.roll(6)
            cell = board["map_param"][6]
            self.assertEqual((cell["effect_id"], cell["effect_param1"], cell["effect_param2"],
                              cell["effect_param4"], cell["item_num"]), (6, 1, 2, 1, 1))
            self.assertEqual(cell["item_name"], self.catalog[2]["name"])
            clock.return_value = now + 20
            self.assertEqual(self.act("sugoroku")["map_param"][6], cell)
            self.land(board, 7)
            self.land(board, 7)
            self.assertCountEqual([c["char_id"] for c in self.act("stock")["stock_array"]], [1, 2])
            self.assertEqual(self.act("sugoroku")["map_param"][6]["effect_param2"], 3)
            clock.return_value = now + 30
            self.assertEqual(self.act("sugoroku")["map_param"][6]["effect_id"], 10)

    def test_invalid_schedule_does_not_replace_active_character(self):
        self.schedule(self.event(2))
        for rows in ([self.event(2), self.event(3)], [dict(self.event(), rewards=[])],
                     [dict(self.event(), rewards=[dict(kind="money", id=0, amount=1, level=0)])],
                     [dict(self.event(), rewards=[dict(kind="character", id=2, amount=2, level=1)])]):
            with self.assertRaises(ValueError):
                self.schedule(*rows)
        self.assertEqual(self.act("sugoroku")["map_param"][6]["effect_param2"], 2)

    def test_free_roll_preserves_original_reward_through_schedule_change(self):
        self.schedule(self.event(3))
        self.roll(1)
        self.schedule()
        with patch("game.event_boards.throw", return_value=[5]):
            self.act("sugoroku_dice_throw_again", sugoroku_id=1)
        board = self.act("sugoroku")
        self.land(board, 7)
        with core.transaction(self.db, Activities, write=False) as tx:
            self.assertIn(3, tx.stock_ids("7"))
            self.assertIsNone(tx.snapshot("7", "sugoroku.gift"))
