"""普通壶格配置及原客户端落点结算。"""
from collections import Counter
from unittest.mock import patch

from database import core
from database.activities import Activities
from game import character_inventory, event_boards, wallet
from tests import test_board_events


class BoardPrizes(test_board_events.BoardEventCase):
    roll = test_board_events.BoardEvents.roll
    land = test_board_events.BoardEvents.land

    def test_prize_weights_cover_exactly_one_hundred_outcomes(self):
        self.assertEqual(Counter(event_boards.pot_reward(i) for i in range(100)),
                         {788: 20, 789: 15, 790: 5, 0: 25, 28: 15, 3: 5, 25: 10, 26: 5})

    def test_paid_landing_survives_reload_and_replay(self):
        with patch("game.event_boards.draw_reward", return_value=39):
            board = self.roll(2)
        cell = board["map_param"][2]
        self.assertEqual((cell["effect_param1"], cell["effect_param2"], cell["effect_param4"]), (1, 790, 1))
        self.assertEqual(self.act("sugoroku")["map_param"], board["map_param"])
        self.land(board, 4, expected=2501)
        self.assertFalse(any(u["char_id"] == 790 for u in self.act("stock")["stock_array"]))
        result = self.land(board, 3)
        self.assertEqual(self.land(board, 3), result)
        self.assertEqual([u["lv"] for u in self.act("stock")["stock_array"] if u["char_id"] == 790], [1])

    def test_separate_turns_settle_the_displayed_prize_once(self):
        for roll, kind, key, amount in [(0, 1, 788, 1), (34, 1, 789, 1), (40, 0, 0, 20),
                                        (79, 3, 28, 50), (80, 3, 3, 1), (94, 3, 25, 1), (99, 3, 26, 1)]:
            with core.transaction(self.db, Activities) as tx, patch("game.event_boards.throw", return_value=[2]):
                tx.put("7", "sugoroku.pos", 1)
                event_boards.roll(tx, "7", [])
            with patch("game.event_boards.draw_reward", return_value=roll):
                board = self.act("sugoroku")
            cell = board["map_param"][2]
            self.assertEqual(tuple(cell[f"effect_param{i}"] for i in (1, 2, 3)), (kind, key, amount))
            self.assertEqual(cell["item_num"], amount)
            self.assertTrue(cell["item_name"])
            if key == 28:
                self.assertEqual(cell["item_name"], "あに玉50個")
            before = wallet.balance(self.db, "7")
            self.land(board, 3)
            self.land(board, 3)
            after = wallet.balance(self.db, "7")
            self.assertEqual(after["money"] - before["money"], 20 if key == 0 else 0)
            self.assertEqual(after["anitama"] - before["anitama"], 50 if key == 28 else 0)
        self.assertEqual({r["item_id"]: r["num"] for r in self.act("user_item")["user_items"]}, {3: 1, 25: 1, 26: 1})
        self.assertCountEqual([u["char_id"] for u in self.act("stock")["stock_array"]], [1, 788, 789])

    def test_full_stock_defers_one_raccoon_until_a_slot_is_free(self):
        with patch("game.event_boards.draw_reward", return_value=22):
            board = self.roll(2)
        with core.transaction(self.db, Activities) as tx:
            batch = character_inventory.GrantBatch(tx, "7", self.catalog)
            while tx.character_count("7") < 100:
                batch.grant(788, level=1)
        self.land(board, 3)
        self.land(board, 3)
        letter, = self.act("mail_list", page=1)["mailList"]
        self.act("mail_open", uid=letter["uid"])
        with core.transaction(self.db, Activities) as tx:
            self.assertNotIn(789, tx.stock_ids("7"))
            tx.move_character("7", 788, 0, store=True)
        for _ in range(2):
            self.act("mail_open", uid=letter["uid"])
        self.assertEqual([u["lv"] for u in self.act("stock")["stock_array"] if u["char_id"] == 789], [1])

    def test_failed_friend_credit_rolls_back_item_and_keeps_the_draw(self):
        with patch("game.event_boards.draw_reward", return_value=96):
            board = self.roll(2)
        with core.transaction(self.db, Activities) as tx:
            tx.store("7", event_boards.FRIEND_CELLS, [68])
        move = dict(sugoroku_id=1, pos_id=68, mass_id=6, add_lap_num=0,
                    move_cnt=0, friendStepItemIdList="[1]")
        with patch("game.event_boards._pickup", side_effect=LookupError("credit refused")):
            self.act("sugoroku_user_update", expected=2501, **move)
        self.assertEqual(self.act("user_item")["user_items"], [])
        self.assertEqual(self.act("sugoroku")["map_param"], board["map_param"])
        self.land(board, 3)
        key, = self.act("user_item")["user_items"]
        self.assertEqual((key["item_id"], key["num"]), (26, 1))
