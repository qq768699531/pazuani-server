import struct
import tempfile
import unittest

from game import quest_map_assets as maps


class QuestAssetsTests(unittest.TestCase):
    def test_row_order_and_bounds(self):
        data = struct.pack("<BHH", 1, 128, 128) + bytes([13, 200] + [7]*126 + [12]*128*127)
        grid = maps._parse(data)
        self.assertEqual((grid.at(1, 0), grid.at(0, 1)), (200, 12))
        self.assertEqual(grid.image_numbers, (7, 12, 13, 200))
        for x, y in ((-1, 0), (0, -1), (128, 0), (0, 128)):
            with self.assertRaises(IndexError):
                grid.at(x, y)
        for bad in (b"", data[:-1], data+b"0", b"\x02"+data[1:]):
            with self.assertRaises(ValueError):
                maps._parse(bad)

    def test_invalid_or_absent_resource(self):
        with tempfile.TemporaryDirectory() as root:
            for key in (True, 0, 51, "1"):
                with self.assertRaises(ValueError):
                    maps.load_map(key, root)
            with self.assertRaises(LookupError):
                maps.load_map(1, root)
