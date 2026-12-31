"""202508140011.mp4, 21.5–55.8 seconds. Signed requests against disposable MySQL."""

from unittest.mock import patch

from database import core
from database.activities import Activities
from tests import fixtures
from tests.test_board_events import BoardEventCase
from game import event_boards, wallet


class VideoBoard(BoardEventCase):
    def test_nine_dice_lap_free_seven_and_two_independent_rewards(self):
        with core.transaction(self.db, Activities) as tx:
            tx.put("7", "sugoroku.laps", 67)
            tx.put("7", "sugoroku.pos", 40)
        self.start("sugoroku")
        self.act("use_bp_sugoroku")
        first = [4, 3, 4, 5, 1, 5, 5, 4, 1]
        second = [2, 1, 4, 2, 3, 3, 1]
        with patch("game.event_boards.throw", return_value=first):
            self.clear(62003)
        board = self.act("sugoroku")
        self.assertEqual(board["dice_no_table"], first)
        self.assertEqual(board["sugoroku_player"]["pos_id"], 15)
        self.assertTrue(board["is_goal_reward"])
        self.assertEqual(board["goal_reward_name"], "幻玉×900")
        start = dict(sugoroku_id=1, mass_id=1, pos_id=26, move_cnt=22, add_lap_num=1, friendStepItemIdList="[]")
        self.act("sugoroku_user_update", **dict(start, move_cnt=21), expected=2501)
        result = self.act("sugoroku_user_update", **start)
        self.assertEqual(result, dict(lap_num=68, is_goal_reward=True, goal_reward_name="幻玉×900"))
        self.assertEqual(self.act("sugoroku_user_update", **start), result)
        self.assertEqual(self.act("sugoroku")["sugoroku_player"]["move_cnt"], 22)
        bp = self.bp()
        with patch("game.event_boards.throw", return_value=second) as throw:
            for _ in range(2):
                self.assertEqual(self.act("sugoroku_dice_throw_again", sugoroku_id=1)["dice_no_table"], second)
            throw.assert_called_once()
        self.assertEqual(self.bp(), bp)
        self.assertEqual(self.act("sugoroku")["dice_no_table"], second)
        with core.transaction(self.db, Activities) as tx:
            tx.store("7", event_boards.FRIEND_CELLS, [29])
        before = wallet.balance(self.db, "7")
        end = dict(sugoroku_id=1, pos_id=29, mass_id=4, move_cnt=0, add_lap_num=0, friendStepItemIdList="[1]")
        for _ in range(2):
            self.act("sugoroku_user_update", **end)
        after = wallet.balance(self.db, "7")
        self.assertEqual(after["money"] - before["money"], 10_000_000)
        self.assertEqual(after["anitama"] - before["anitama"], 50)
        mail, = self.act("mail_list", page=1)["mailList"]
        for _ in range(2):
            self.act("mail_open", uid=mail["uid"])
        self.assertEqual({x["item_id"]: x["num"] for x in self.act("user_item")["user_items"]}, {18: 900})

    def test_sparse_grid_has_separate_route_order(self):
        board = self.act("sugoroku")
        self.assertEqual((board["yoko_mass_max"], board["tate_mass_max"]), (14, 13))
        cells = board["map_param"]
        self.assertEqual([x["index"] for x in cells], list(range(49)))
        self.assertEqual(len({x["pos_id"] for x in cells}), 49)
        self.assertEqual([x["pos_id"] for x in cells if x["effect_id"] == 7], [40, 146])

    def test_cloak_and_random_dice(self):
        def rank(model, level):
            return event_boards._cloak(dict(param=dict(model_id=model), awake_param=dict(lv=level), skill=[]))

        self.assertEqual([rank(9013, 0), rank(9314, 0), rank(9171, 99), rank(9491, 99)], [4, 2, 5, 5])
        with patch("game.event_boards.secrets.randbelow", side_effect=[99, 3, 2, 3, 4, 0, 4, 4, 3, 0]):
            self.assertEqual(event_boards.throw([]), [4, 3, 4, 5, 1, 5, 5, 4, 1])
        with patch("game.event_boards.secrets.randbelow", side_effect=lambda n: n - 1):
            self.assertEqual(event_boards.throw([1, 2, 3, 4, 5, 5]), [6, 6, 6, 1, 1, 2, 2, 3, 3])

    def test_three_steps_and_full_wallet(self):
        self.start("sugoroku")
        self.act("use_bp_sugoroku")
        with patch("game.event_boards.throw", return_value=[6, 6, 1]):
            self.clear(62003)
        move = dict(sugoroku_id=1, add_lap_num=0, move_cnt=0, friendStepItemIdList="[]")
        self.act("sugoroku_user_update", pos_id=178, mass_id=2, expected=2501, **move)
        self.act("sugoroku_user_update", pos_id=168, mass_id=10, **move)
        self.start("sugoroku")
        self.act("use_bp_sugoroku")
        with patch("game.event_boards.throw", return_value=[6, 6, 5, 5]):
            self.clear(62003)
        fixtures.update_wallet(self.db, "7", 2**31 - 1, 0)
        for _ in range(2):
            self.act("sugoroku_user_update", pos_id=29, mass_id=4, **move)
        self.assertEqual(self.money(), 2**31 - 1)
        self.assertEqual(self.act("mail_num")["notOpenNum"], 1)
        fixtures.update_wallet(self.db, "7", 0, 0)
        self.assertEqual(self.act("mail_all_open")["money"], 10_000_000)
