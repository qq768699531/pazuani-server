import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from game.admin import copy_preview_assets


class CopyPreviewAssetsTests(unittest.TestCase):
    def test_only_registered_assets_copied_and_existing_destination_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            resources = root / "resources"
            bundle = resources / "UI" / "img_character" / "texture_char" / "No_1.assetbundle"
            bundle.parent.mkdir(parents=True)
            bundle.write_bytes(b"registered")
            (bundle.parent / "No_2.assetbundle").write_bytes(b"unregistered")
            index = root / "list"
            index.write_text("0,UI/img_character/texture_char/No_1,1,\n"
                             "0,UI/img_character/texture_char/No_3,1,\n"
                             "0,UI/other/No_2,1,\n", encoding="utf-8")
            metadata = root / "metadata"
            metadata.write_bytes(b"metadata")
            unity = root / "unity"
            for name in ("GameObject/UI_common_2.prefab", "Texture2D/UI_common_2.png"):
                target = unity / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(name.encode())
            checksums = {"global-metadata.dat": hashlib.sha256(b"metadata").hexdigest()}
            for name in ("GameObject/UI_common_2.prefab", "Texture2D/UI_common_2.png"):
                checksums[name] = hashlib.sha256(name.encode()).hexdigest()
            destination = root / "copy"
            with mock.patch.object(copy_preview_assets, "VERIFIED", checksums):
                copy_preview_assets.copy_assets(resources, [index], metadata, unity, destination)
                with self.assertRaises(FileExistsError):
                    copy_preview_assets.copy_assets(resources, [index], metadata, unity, destination)
            self.assertEqual((destination / "registered.txt").read_text(encoding="ascii"),
                             "UI/img_character/texture_char/No_1.assetbundle\n")
            self.assertEqual((destination / bundle.relative_to(resources)).read_bytes(), b"registered")
            self.assertFalse((destination / bundle.relative_to(resources).with_name("No_2.assetbundle")).exists())
