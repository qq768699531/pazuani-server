import struct
import tempfile
import unittest
import io
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from PIL import Image

from admin import preview as admin_preview


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        admin_preview._decode.cache_clear()
        path = Path(self.directory.name)
        self.metadata = path / "metadata"
        self.metadata.write_bytes(b"fixture")
        self.bundle = path / "UI" / "img_character" / "texture_char" / "No_1.assetbundle"
        self.bundle.parent.mkdir(parents=True)
        self.bundle.write_bytes(struct.pack("<4I", 1, 7, 0x5E8310FA, 17) + b"x" * 20)
        (path / "registered.txt").write_text("UI/img_character/texture_char/No_1.assetbundle\n", encoding="ascii")
        self.catalog = admin_preview.PreviewCatalog(path)

    def test_registered_character_texture_decodes_and_unknown_is_rejected(self):
        image = SimpleNamespace(save=lambda output, format: output.write(b"\x89PNG\r\n\x1a\nfixture"))
        texture = SimpleNamespace(m_Name="No_1", m_Width=512, m_Height=512,
                                  m_StreamData=SimpleNamespace(size=0, path=""), image=image)
        obj = SimpleNamespace(type=SimpleNamespace(name="Texture2D"), read=lambda: texture)
        with (mock.patch.object(admin_preview, "_header", return_value=b"h" * 29),
              mock.patch.object(admin_preview.UnityPy, "load", return_value=SimpleNamespace(objects=[obj]))):
            data = admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", self.metadata)
            self.assertTrue(data.startswith(b"\x89PNG"))
            with self.assertRaises(LookupError):
                admin_preview.character_image(self.catalog, {"model_id": 2}, "portrait", self.metadata)
            with self.assertRaises(LookupError):
                admin_preview.character_image(self.catalog, {"model_id": 1}, "../../metadata", self.metadata)

    def test_streamed_texture_rejected(self):
        texture = SimpleNamespace(m_Name="No_1", m_Width=512, m_Height=512,
                                  m_StreamData=SimpleNamespace(size=4, path="external"))
        obj = SimpleNamespace(type=SimpleNamespace(name="Texture2D"), read=lambda: texture)
        with (mock.patch.object(admin_preview, "_header", return_value=b"h" * 29),
              mock.patch.object(admin_preview.UnityPy, "load", return_value=SimpleNamespace(objects=[obj]))):
            with self.assertRaisesRegex(admin_preview.PreviewError, "decode_failed"):
                admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", self.metadata)

    def test_attribute_color_multiplication_preserves_alpha(self):
        image = Image.new("RGBA", (1, 1), (100, 160, 200, 123))
        source = io.BytesIO()
        image.save(source, format="PNG")
        for attribute, expected in {
            0: (100, 0, 0, 123), 1: (0, 160, 200, 123),
            2: (0, 160, 0, 123), 3: (100, 160, 0, 123),
            4: (100, 0, 200, 123), -1: (100, 56, 200, 123),
        }.items():
            with self.subTest(attribute=attribute):
                result = admin_preview._tint(source.getvalue(), attribute)
                self.assertEqual(Image.open(io.BytesIO(result)).getpixel((0, 0)), expected)

    def test_special_icon_rejects_missing_unverified_and_unknown_sources(self):
        with self.assertRaises(LookupError):
            admin_preview.special_icon(None, 0, 0)
        with self.assertRaises(LookupError):
            admin_preview.special_icon(Path(self.directory.name), 20, 0)
        with self.assertRaises(ValueError):
            admin_preview.special_icon(Path(self.directory.name), 0, True)

    def test_preview_failure_reasons_are_specific(self):
        character = {"model_id": 1}
        with self.assertRaisesRegex(admin_preview.PreviewError, "resource_root_missing"):
            admin_preview.character_image(SimpleNamespace(configured=False), character, "portrait", None)
        with self.assertRaisesRegex(admin_preview.PreviewError, "resource_missing"):
            admin_preview.character_image(self.catalog, {"model_id": 2}, "portrait", None)
        with self.assertRaisesRegex(admin_preview.PreviewError, "metadata_missing"):
            admin_preview.character_image(self.catalog, character, "portrait", None)
        with self.assertRaisesRegex(admin_preview.PreviewError, "metadata_mismatch"):
            admin_preview.character_image(self.catalog, character, "portrait", self.metadata)
        with mock.patch.object(admin_preview, "UnityPy", None):
            with self.assertRaisesRegex(admin_preview.PreviewError, "dependency_missing"):
                admin_preview.character_image(self.catalog, character, "portrait", self.metadata)
        with self.assertRaisesRegex(admin_preview.PreviewError, "atlas_missing"):
            admin_preview.special_icon(None, 0, 0)
        root = Path(self.directory.name)
        (root / "GameObject").mkdir()
        (root / "Texture2D").mkdir()
        (root / "GameObject" / "UI_common_2.prefab").write_bytes(b"bad")
        (root / "Texture2D" / "UI_common_2.png").write_bytes(b"bad")
        with self.assertRaisesRegex(admin_preview.PreviewError, "atlas_invalid"):
            admin_preview.special_icon(root, 0, 0)

    def test_manifest_is_required_and_only_registered_files_are_available(self):
        root = Path(self.directory.name)
        self.assertIsNone(self.catalog.find("UI/img_character/texture_char/No_2.assetbundle"))
        with self.assertRaisesRegex(admin_preview.PreviewError, "resource_root_missing"):
            admin_preview.character_image(admin_preview.PreviewCatalog(root / "absent"),
                                          {"model_id": 1}, "portrait", None)
        (root / "registered.txt").write_text("../secret\n", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "manifest"):
            admin_preview.PreviewCatalog(root)

    def test_registered_symlink_outside_copy_is_rejected(self):
        source = self.bundle
        original_resolve = Path.resolve
        outside = Path(self.directory.name).parent / "outside.assetbundle"

        def resolve(path, *args, **kwargs):
            return outside if path == source else original_resolve(path, *args, **kwargs)

        with mock.patch.object(Path, "resolve", resolve):
            with self.assertRaisesRegex(admin_preview.PreviewError, "resource_missing"):
                admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", self.metadata)

    def test_default_paths_use_admin_copy(self):
        root = Path(self.directory.name)
        with mock.patch.object(admin_preview, "_ASSETS", root):
            self.assertEqual(admin_preview.metadata_path(root, None), root / "global-metadata.dat")
            self.assertEqual(admin_preview.atlas_root(root, None), root)
            self.assertTrue(admin_preview.local_catalog().configured)
