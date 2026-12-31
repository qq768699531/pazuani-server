"""6.3.0 PanelBg coverage at the signed board's camera stops."""
from ctypes import c_float

from tests.test_board_events import BoardEventCase


class SugorokuBackground(BoardEventCase):
    def test_all_camera_stops_keep_the_viewport_covered(self):
        board = self.act("sugoroku")
        rate = c_float(board["map_move_rate_x"]).value
        self.assertGreater(rate, 0)
        self.assertGreater(board["map_move_rate_y"], 0)
        for cell in board["map_param"]:
            with self.subTest(position=cell["pos_id"]):
                y, x = divmod(cell["pos_id"] - 1, board["yoko_mass_max"])
                shift = c_float((94 * x - 20 * y) * rate).value
                right = 548 - shift
                self.assertLessEqual(right - 1088, -321)
                self.assertGreaterEqual(right, 321)
