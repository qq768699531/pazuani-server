from pathlib import Path
import struct
import tempfile
import unittest

from game import quest_campaign
from resources import quest_map_assets as maps


class QuestAssetsTests(unittest.TestCase):
    def test_original_grids_use_visible_barriers_instead_of_solid_color_chips(self):
        # UI_quest.png: 14 washes out in game, 21 is black and 22 is cyan.
        barriers = {}
        for number in range(1, 51):
            grid = maps.load_map(number, "runtime")
            course = quest_campaign.course(grid, number)
            for mass in course["quest"]["quest_map_mass"]:
                code = mass["mass_type"]
                if code in (14, 21, 22):
                    self.assertNotEqual(mass["move_flag"], 0)
                    barriers.setdefault(code, set()).add(mass["image_no"])
        self.assertEqual(barriers, {14: {3}, 21: {23}, 22: {24}})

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

    def test_text_asset_without_a_main_asset_cannot_initialize_a_map(self):
        import UnityPy
        from fsspec.implementations.memory import MemoryFileSystem
        from resources import preview

        root = Path("runtime/resource").resolve()
        original = root / "QuestMap/map_001.assetbundle"
        raw, _ = preview._read_bundle(original, original.stat().st_size, preview.metadata_path(root.parent, root))
        env = UnityPy.load(raw, fs=MemoryFileSystem(), path="")
        container, = (obj.read() for obj in env.objects if obj.type.name == "AssetBundle")
        container.m_MainAsset.asset.m_PathID = 0
        container.save()
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "resource/QuestMap/map_001.assetbundle"
            file.parent.mkdir(parents=True)
            file.write_bytes(env.file.save())
            with self.assertRaisesRegex(ValueError, "main asset"):
                maps.load_map(1, directory)

    def test_invalid_or_absent_resource(self):
        with tempfile.TemporaryDirectory() as root:
            for key in (True, 0, 51, "1"):
                with self.assertRaises(ValueError):
                    maps.load_map(key, root)
            with self.assertRaises(LookupError):
                maps.load_map(1, root)
