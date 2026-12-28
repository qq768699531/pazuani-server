"""6.3.0 PanelBg coverage at the signed board's camera stops."""
from ctypes import c_float

from tests.test_board_events import BoardEventCase


class SugorokuBackground(BoardEventCase):
    def test_start_seventh_and_final_tile_keep_the_viewport_covered(self):
        board = self.act("sugoroku")
        self.assertEqual(board["tate_mass_max"], 1)
        rate = c_float(board["map_move_rate_x"]).value
        cells = board["map_param"]
        self.assertEqual((cells[0]["pos_id"], cells[6]["pos_id"]), (board["start_pos_id"], 7))
        for cell in (cells[0], cells[6], cells[-1]):
            with self.subTest(position=cell["pos_id"]):
                # The camera follows Panel. UpdateBG multiplies its offset by
                # the supplied single-precision rate before positioning PanelBg.
                shift = c_float(94 * cell["index"] * rate).value
                right = 548 - shift
                self.assertLessEqual(right - 1088, -321)
                self.assertGreaterEqual(right, 321)
                if cell == cells[-1]:
                    # Keep all available parallax up to the last whole UI unit.
                    self.assertLess(right, 322)
