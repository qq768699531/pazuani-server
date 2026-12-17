import struct
import tempfile
import unittest
import io
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from PIL import Image

from admin import preview as admin_preview
from admin import preview_worker
from resource_catalog import ResourceCatalog


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        path = Path(self.directory.name)
        self.metadata = path / "metadata"
        self.metadata.write_bytes(b"fixture")
        self.bundle = path / "UI" / "img_character" / "texture_char" / "No_1.assetbundle"
        self.bundle.parent.mkdir(parents=True)
        self.bundle.write_bytes(struct.pack("<4I", 1, 7, 0x5E8310FA, 17) + b"x" * 20)
        index = path / "index.txt"
        index.write_text("0,UI/img_character/texture_char/No_1,1,\n", encoding="ascii")
        self.catalog = ResourceCatalog(path, {"AssetList.txt": index})

    def test_registered_character_texture_decodes_and_unknown_is_rejected(self):
        with (mock.patch.object(admin_preview, "_header", return_value=b"h" * 29),
              mock.patch.object(admin_preview, "_run_decoder", return_value=b"\x89PNG\r\n\x1a\nfixture") as decode):
            data = admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", self.metadata)
            self.assertTrue(data.startswith(b"\x89PNG"))
            decode.assert_called_once_with(b"h" * 29 + b"x" * 20, "No_1")
            with self.assertRaises(LookupError):
                admin_preview.character_image(self.catalog, {"model_id": 2}, "portrait", self.metadata)
            with self.assertRaises(LookupError):
                admin_preview.character_image(self.catalog, {"model_id": 1}, "../../metadata", self.metadata)

    def test_streamed_texture_rejected(self):
        texture = SimpleNamespace(m_Name="No_1", m_Width=512, m_Height=512,
                                  m_StreamData=SimpleNamespace(size=4, path="external"))
        obj = SimpleNamespace(type=SimpleNamespace(name="Texture2D"), read=lambda: texture)
        with mock.patch.object(admin_preview.UnityPy, "load", return_value=SimpleNamespace(objects=[obj])):
            with self.assertRaisesRegex(ValueError, "streamed"):
                preview_worker._decode(b"data", "No_1")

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
        with self.assertRaisesRegex(admin_preview.PreviewError, "resource_not_registered"):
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

    def test_only_registered_files_are_available(self):
        root = Path(self.directory.name)
        unlisted = root / "UI" / "img_character" / "texture_char" / "No_2.assetbundle"
        unlisted.write_bytes(self.bundle.read_bytes())
        with self.assertRaisesRegex(admin_preview.PreviewError, "resource_not_registered"):
            admin_preview.character_image(self.catalog, {"model_id": 2}, "portrait", None)
        self.bundle.unlink()
        with self.assertRaisesRegex(admin_preview.PreviewError, "resource_file_missing"):
            admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", None)

    def test_registered_symlink_outside_copy_is_rejected(self):
        source = self.bundle
        original_resolve = Path.resolve
        outside = Path(self.directory.name).parent / "outside.assetbundle"

        def resolve(path, *args, **kwargs):
            return outside if path == source else original_resolve(path, *args, **kwargs)

        with mock.patch.object(Path, "resolve", resolve):
            with self.assertRaisesRegex(admin_preview.PreviewError, "resource_file_missing"):
                admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", self.metadata)

    def test_default_metadata_path_is_inside_runtime(self):
        root = Path(self.directory.name)
        self.assertEqual(admin_preview.metadata_path(root, None), root / "preview-global-metadata.dat")
        self.assertEqual(admin_preview.atlas_root(root, None), root / "resource")

    def test_atlas_root_defaults_to_runtime_resource_and_keeps_explicit_override(self):
        root = Path(self.directory.name).resolve()
        self.assertEqual(admin_preview.atlas_root(root, None), root / "resource")
        self.assertEqual(admin_preview.atlas_root(root, root / "elsewhere"), root / "resource")
        override = root / "preview-unity-assets-root.txt"
        override.write_text("custom-root\n", encoding="utf-8")
        self.assertEqual(admin_preview.atlas_root(root, root / "resource"), Path("custom-root"))
        override.write_text("  \n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "empty"):
            admin_preview.atlas_root(root, root / "resource")

    def test_default_atlas_root_reports_missing_atlas(self):
        root = Path(self.directory.name)
        (root / "resource").mkdir()
        with self.assertRaisesRegex(admin_preview.PreviewError, "atlas_missing"):
            admin_preview.special_icon(admin_preview.atlas_root(root, None), 0, 0)

    def test_explicit_override_can_select_reviewed_atlas(self):
        root = Path(self.directory.name).resolve()
        prefab = root / "GameObject" / "UI_common_2.prefab"
        atlas = root / "Texture2D" / "UI_common_2.png"
        prefab.parent.mkdir()
        atlas.parent.mkdir()
        prefab.write_bytes(b"bad")
        atlas.write_bytes(b"bad")
        (root / "preview-unity-assets-root.txt").write_text(str(root), encoding="utf-8")
        with self.assertRaisesRegex(admin_preview.PreviewError, "atlas_invalid"):
            admin_preview.special_icon(admin_preview.atlas_root(root, None), 0, 0)

    def test_special_icon_rejects_atlas_source_escaping_root(self):
        root = Path(self.directory.name).resolve()
        prefab = root / "GameObject" / "UI_common_2.prefab"
        atlas = root / "Texture2D" / "UI_common_2.png"
        prefab.parent.mkdir()
        atlas.parent.mkdir()
        prefab.write_bytes(b"bad")
        atlas.write_bytes(b"bad")
        outside = root.parent / "outside-atlas.png"
        original_resolve = Path.resolve

        def resolve(path, *args, **kwargs):
            return outside if path == atlas else original_resolve(path, *args, **kwargs)

        with mock.patch.object(Path, "resolve", resolve):
            with self.assertRaisesRegex(admin_preview.PreviewError, "atlas_missing"):
                admin_preview.special_icon(root, 0, 0)

    def test_paired_metadata_without_copy_and_explicit_override(self):
        root = Path(self.directory.name).resolve() / "runtime"
        paired = root / "resource" / "il2cpp" / "Metadata" / "global-metadata.dat"
        paired.parent.mkdir(parents=True)
        paired.touch()
        self.assertEqual(admin_preview.metadata_path(root, root / "resource"), paired)
        override = root / "preview-global-metadata.dat"
        override.touch()
        self.assertEqual(admin_preview.metadata_path(root, root / "resource"), override)

    def test_unityfs_does_not_require_metadata(self):
        self.bundle.write_bytes(b"UnityFS\0" + b"x" * 24)
        with mock.patch.object(admin_preview, "_run_decoder", return_value=b"PNG") as load:
            self.assertEqual(admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", None), b"PNG")
            load.assert_called_once_with(self.bundle.read_bytes(), "No_1")

    def test_bad_and_oversized_unityfs_are_rejected(self):
        self.bundle.write_bytes(b"UnityFS\0" + b"\0" * 24)
        with self.assertRaisesRegex(admin_preview.PreviewError, "decode_failed"):
            admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", None)
        with mock.patch.object(admin_preview, "_MAX_BUNDLE", 16):
            with self.assertRaisesRegex(admin_preview.PreviewError, "decode_failed"):
                admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", None)

    def test_oversized_texture_is_rejected_before_render(self):
        texture = SimpleNamespace(m_Name="No_1", m_Width=4097, m_Height=1)
        obj = SimpleNamespace(type=SimpleNamespace(name="Texture2D"), read=lambda: texture)
        with mock.patch.object(admin_preview.UnityPy, "load", return_value=SimpleNamespace(objects=[obj])):
            with self.assertRaisesRegex(ValueError, "dimensions"):
                preview_worker._decode(b"data", "No_1")

    def test_worker_memory_limit_blocks_large_allocation(self):
        code = ("from admin.preview_worker import _limit_resources; "
                "_limit_resources(); "
                "bytearray(600 * 1024 * 1024)")
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=20)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"MemoryError", result.stderr)

    def test_worker_rejects_bundle_with_excessive_uncompressed_size(self):
        body = (b"UnityFS\0" + struct.pack(">I", 6) + b"5.x.x\0" + b"2018.4.0f1\0"
                + struct.pack(">QIII", 128, 16, 0x7fffffff, 2) + b"\0" * 16)
        from UnityPy.files import BundleFile
        with mock.patch.object(BundleFile, "decompress_data", side_effect=ValueError("test")) as decompress:
            with self.assertRaises(ValueError):
                admin_preview.UnityPy.load(body)
            self.assertEqual(decompress.call_args.args[1], 0x7fffffff)
        with self.assertRaisesRegex(admin_preview.PreviewError, "decode_failed"):
            admin_preview._run_decoder(body, "No_1")

    def test_worker_fails_closed_and_reports_timeout(self):
        with mock.patch.object(admin_preview.subprocess, "run",
                               return_value=SimpleNamespace(returncode=3, stdout=b"")):
            with self.assertRaisesRegex(admin_preview.PreviewError, "decode_guard_unavailable"):
                admin_preview._run_decoder(b"fixture", "No_1")
        with mock.patch.object(admin_preview.subprocess, "run",
                               side_effect=subprocess.TimeoutExpired("decoder", 20)):
            with self.assertRaisesRegex(admin_preview.PreviewError, "decode_limit_exceeded"):
                admin_preview._run_decoder(b"fixture", "No_1")

    def test_metadata_symlink_outside_runtime_is_rejected(self):
        outside = Path(self.directory.name).parent / "outside-metadata"
        original_resolve = Path.resolve
        def resolve(path, *args, **kwargs):
            return outside if path == self.metadata else original_resolve(path, *args, **kwargs)
        with mock.patch.object(Path, "resolve", resolve):
            with self.assertRaisesRegex(admin_preview.PreviewError, "metadata_missing"):
                admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", self.metadata)
