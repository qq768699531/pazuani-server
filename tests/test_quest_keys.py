"""Real signed board requests on a fresh save and the Android map bundle."""

from pathlib import Path
from unicodedata import east_asian_width
from unittest import TestCase

from game import quest_campaign
from resources import quest_map_assets
from tests.test_board_events import BoardEventCase


class BoardLayout(TestCase):
    def test_board_fits_the_two_sample_lines_of_twenty_full_width_characters(self):
        for map_id in quest_map_assets.MAP_IDS:
            with self.subTest(map_id=map_id):
                grid = quest_map_assets.load_map(map_id, Path("runtime").resolve())
                board = quest_campaign.course(grid, map_id)["boards"][str(map_id)]
                lines = board.format(keys=1).splitlines()
                self.assertEqual(len(lines), 2)
                for line in lines:
                    self.assertLessEqual(sum(2 if east_asian_width(c) in "WFA" else 1 for c in line), 40, line)


class QuestKeys(BoardEventCase):
    def test_board_reads_current_key_before_battle_and_after_unlock(self):
        self.act("quest")
        board = self.act("quest_board", board_id=1)["text"]
        self.assertIn("銅の鍵(36,100)", board)
        self.assertIn("所持0", board)
        self.assertIn("扉(35,99)", board)
        self.assertIn("熱血足軽(36,99)", board)
        self.assertLess(board.index("熱血足軽"), board.index("扉"))
        self.assertEqual(len(board.splitlines()), 2)
        self.act("quest_user_update", quest_id=1, map_id=1, old_pos_id_x=36, old_pos_id_y=101,
                 pos_id_x=36, pos_id_y=100, obj_type=13, search_point_id_list="[1]", set_hp_rate=1.0,
                 friendStepItemIdList="[]", friendStepItemNumList="[]")
        self.assertIn("所持1", self.act("quest_board", board_id=1)["text"])
        self.assertEqual(self.act("quest_board", user="8", board_id=1)["text"], board)
        self.first_guard()
        self.clear(62004)
        self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=True,
                 obj_type=29, set_hp_rate=1.0)
        self.assertEqual(self.act("quest_init")["map_id"], 1)
        self.assertEqual(self.act("quest")["quest_player"]["key_num_array"], [1, 0, 0, 0, 0])
        self.assertTrue(self.act("quest_open_door", quest_id=1, map_id=1, pos_id_x=35, pos_id_y=99,
                                 obj_type=8)["is_open"])
        self.assertIn("所持0", self.act("quest_board", board_id=1)["text"])
        self.assertEqual(self.act("quest")["quest_player"]["remaining_step_num"], 3)
