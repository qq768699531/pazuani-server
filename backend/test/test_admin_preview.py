import hashlib
import struct
import tempfile
import unittest
import io
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from PIL import Image

from admin import preview as admin_preview
from admin import preview_worker
from resource_catalog import ResourceCatalog


def fixture(kind):
    # Minimal uncompressed UnityFS with one v17 serialized file, no type tree.
    pack = struct.pack
    obj = pack("<I4s", 4, b"demo")
    if kind == 49:
        obj += pack("<I4s", 4, b"test")
    else:
        obj += pack("<12i", 0, 0, 1, 1, 4, 4, 1, 1, 0, 1, 2, 0)
        obj += pack("<8i", 1, 0, 0, 0, 0, 0, 1, 4) + bytes(16)
    meta = b"2018.4.0f1\0" + pack("<i?ii?h16xi", 13, False, 1, kind, False, -1, 1)
    meta += bytes(-len(meta) % 4) + pack("<qIIiiiB", 2**54 + 1, 0, len(obj), 0, 0, 0, 0)
    file = pack(">4I4x", len(meta), 128 + len(obj), 17, 128) + meta
    file = file.ljust(128, b"\0") + obj
    info = pack(">16xIIIHIqqI", 1, len(file), len(file), 0, 1, 0, len(file), 4) + b"CAB-demo\0"
    header = b"UnityFS\0" + pack(">I", 6) + b"5.x.x\x002018.4.0f1\0"
    return header + pack(">QIII", len(header) + 20 + len(info) + len(file), len(info),
                         len(info), 64) + info + file


class PreviewTests(unittest.TestCase):
    def setUp(self):
        admin_preview._clear_caches()
        self.addCleanup(admin_preview._clear_caches)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.addCleanup(admin_preview.shutdown)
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

    def test_character_preview_cache_reuses_decode_and_returns_same_output(self):
        png = b"\x89PNG\r\n\x1a\ncached"
        with (mock.patch.object(admin_preview, "_header", return_value=b"h" * 29),
              mock.patch.object(admin_preview, "_run_decoder", return_value=png) as decode):
            first = admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", self.metadata)
            second = admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", self.metadata)
            self.assertEqual((first, second), (png, png))
            decode.assert_called_once_with(b"h" * 29 + b"x" * 20, "No_1")

    def test_character_preview_cache_invalidates_changed_bundle(self):
        first_png = b"\x89PNG\r\n\x1a\nfirst"
        second_png = b"\x89PNG\r\n\x1a\nsecond"
        with (mock.patch.object(admin_preview, "_header", return_value=b"h" * 29),
              mock.patch.object(admin_preview, "_run_decoder", side_effect=[first_png, second_png]) as decode):
            self.assertEqual(admin_preview.character_image(
                self.catalog, {"model_id": 1}, "portrait", self.metadata), first_png)
            self.bundle.write_bytes(struct.pack("<4I", 1, 7, 0x5E8310FA, 17) + b"y" * 21)
            self.assertEqual(admin_preview.character_image(
                self.catalog, {"model_id": 1}, "portrait", self.metadata), second_png)
            self.assertEqual(decode.call_count, 2)

    def test_character_preview_cache_invalidates_changed_metadata(self):
        png = b"\x89PNG\r\n\x1a\nvalue"
        with (mock.patch.object(admin_preview, "_header",
                                side_effect=[b"h" * 29, admin_preview.PreviewError("metadata_mismatch")]) as header,
              mock.patch.object(admin_preview, "_run_decoder", return_value=png) as decode):
            self.assertEqual(admin_preview.character_image(
                self.catalog, {"model_id": 1}, "portrait", self.metadata), png)
            self.metadata.write_bytes(b"changed-metadata")
            with self.assertRaisesRegex(admin_preview.PreviewError, "metadata_mismatch"):
                admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", self.metadata)
            self.assertEqual(header.call_count, 2)
            decode.assert_called_once()

    def test_character_preview_failure_is_not_cached(self):
        png = b"\x89PNG\r\n\x1a\nrecovered"
        with (mock.patch.object(admin_preview, "_header", return_value=b"h" * 29),
              mock.patch.object(admin_preview, "_run_decoder",
                                side_effect=[admin_preview.PreviewError("decode_failed"), png]) as decode):
            with self.assertRaisesRegex(admin_preview.PreviewError, "decode_failed"):
                admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", self.metadata)
            self.assertEqual(admin_preview.character_image(
                self.catalog, {"model_id": 1}, "portrait", self.metadata), png)
            self.assertEqual(decode.call_count, 2)

    def test_metadata_header_cache_hits_and_rejects_changed_file(self):
        header = b"h" * 29
        body = bytearray(admin_preview._HEADER_OFFSET + len(header))
        body[admin_preview._HEADER_OFFSET:] = header
        body_hash = hashlib.sha256(body).hexdigest()
        header_hash = hashlib.sha256(header).hexdigest()
        metadata = Path(self.directory.name) / "synthetic-metadata.dat"
        metadata.write_bytes(body)
        original_sha256 = hashlib.sha256
        with (mock.patch.object(admin_preview, "_METADATA_HASH", body_hash),
              mock.patch.object(admin_preview, "_HEADER_HASH", header_hash),
              mock.patch.object(admin_preview.hashlib, "sha256", wraps=original_sha256) as digest):
            stat = metadata.stat()
            self.assertEqual(admin_preview._header(str(metadata), stat.st_size, stat.st_mtime_ns), header)
            self.assertEqual(admin_preview._header(str(metadata), stat.st_size, stat.st_mtime_ns), header)
            self.assertEqual(digest.call_count, 2)
            metadata.write_bytes(b"changed")
            changed = metadata.stat()
            with self.assertRaisesRegex(admin_preview.PreviewError, "metadata_mismatch"):
                admin_preview._header(str(metadata), changed.st_size, changed.st_mtime_ns)
            self.assertEqual(digest.call_count, 3)

    def test_bounded_cache_enforces_bounds_and_is_thread_safe(self):
        cache = admin_preview._BoundedCache(3, 10)
        cache.put("a", b"12345", 5)
        cache.put("b", b"67890", 5)
        self.assertEqual(cache.get("a"), b"12345")
        cache.put("c", b"abcde", 5)
        self.assertIsNone(cache.get("b"))
        self.assertEqual(cache.get("a"), b"12345")
        cache.put("too-big", b"x" * 11, 11)
        self.assertIsNone(cache.get("too-big"))

        def worker(number):
            for index in range(100):
                key = f"{number}:{index % 5}"
                cache.put(key, b"x" * 5, 5)
                cache.get(key)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(worker, range(8)))
        self.assertLessEqual(len(cache._entries), 3)
        self.assertLessEqual(cache._bytes, 10)

    def test_reviewed_avatar_crops_preserve_alpha_and_frame_the_subject(self):
        from admin import avatars

        self.assertEqual(len(avatars.CROPS), 128)
        for crop in avatars.CROPS.values():
            x, y, diameter = crop
            self.assertTrue(0 < min(x, y, diameter) <= max(x, y, diameter) <= 144)
        source = Image.new("RGBA", (288, 288), (240, 50, 30, 128))
        # Distinct mark near the foot of the portrait, outside a centered crop.
        source.paste((10, 30, 250, 255), (140, 232, 156, 252))
        icon = avatars.thumbnail(source, avatars.CROPS[5057])
        self.assertEqual(icon.size, (128, 128))
        self.assertEqual(icon.getpixel((64, 64)), (10, 30, 250, 255))
        self.assertEqual(icon.getpixel((64, 20))[3], 128)
        self.assertFalse(icon.getpixel((0, 0))[3])
        self.assertFalse(icon.getpixel((64, 126))[3])
        with self.assertRaisesRegex(ValueError, "empty"):
            avatars.thumbnail(Image.new("RGBA", (256, 256)), avatars.CROPS[4916])

    def test_avatar_generation_preserves_source_framing_and_decodes_new_texture(self):
        header = b"UnityFS\0".ljust(29, b"h")
        png = preview_worker._encode_png(Image.new("RGBA", (128, 128), "blue"))
        prefix = self.bundle.read_bytes()[:16]
        with (mock.patch.object(admin_preview, "_header", return_value=header),
              mock.patch.object(admin_preview, "_resident_call", side_effect=[header + b"icon", png]) as run):
            result = admin_preview.generate_avatar(self.bundle, 4916, self.metadata)
        self.assertEqual(run.call_args_list, [
            mock.call(1, "No_4916", header + b"x" * 20),
            mock.call(0, "S_No_4916", header + b"icon"),
        ])
        self.assertEqual(result, prefix + b"icon")
        self.assertEqual(self.bundle.read_bytes(), prefix + b"x" * 20)

    def test_avatar_generation_rejects_a_portrait_sized_result(self):
        header = b"UnityFS\0".ljust(29, b"h")
        png = preview_worker._encode_png(Image.new("RGBA", (512, 512), "blue"))
        with (mock.patch.object(admin_preview, "_header", return_value=header),
              mock.patch.object(admin_preview, "_resident_call", side_effect=[header + b"icon", png]),
              self.assertRaisesRegex(admin_preview.PreviewError, "invalid_avatar_bundle")):
            admin_preview.generate_avatar(self.bundle, 4916, self.metadata)

    def test_avatar_bundle_uses_its_own_cab_and_path_with_the_original_pointer(self):
        from admin import avatars

        texture = mock.Mock(m_Name="No_4916", image=Image.new("RGBA", (256, 256), "blue"))
        texture.object_reader.path_id = 19
        pointer = SimpleNamespace(asset=SimpleNamespace(m_PathID=19))
        container = mock.Mock(m_MainAsset=pointer, m_Container=[
            ("assets/resources/ui/img_character/texture_char/no_4916.png", pointer)])
        asset = SimpleNamespace(type=SimpleNamespace(name="AssetBundle"), read=lambda: container)
        bundle = mock.Mock(files={"CAB-No_4916": object()})
        environment = SimpleNamespace(objects=[texture, asset], file=bundle)
        with self.assertRaisesRegex(ValueError, "reference"):
            texture.object_reader.path_id = 20
            avatars.build(environment, texture)
        texture.object_reader.path_id = 19
        avatars.build(environment, texture)
        self.assertEqual(list(bundle.files), ["CAB-S_No_4916"])
        self.assertEqual(texture.m_Name, "S_No_4916")
        self.assertEqual(texture.set_image.call_args.args[0].size, (128, 128))
        self.assertEqual(container.m_Container,
                         [("assets/resources/ui/img_character_s/texture_char_s/s_no_4916.png", pointer)])
        self.assertIs(container.m_MainAsset, pointer)
        texture.save.assert_called_once()
        container.save.assert_called_once()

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

    def test_attribute_icon_extracts_verified_sprites_by_original_mapping(self):
        root = Path(self.directory.name) / "atlas"
        (root / "GameObject").mkdir(parents=True)
        (root / "Texture2D").mkdir()
        names = [f"icon_puzzle{number:02d}" for number in range(1, 21)]
        names += list(admin_preview._ATTRIBUTE_SPRITES)
        blocks = []
        atlas = Image.new("RGBA", (2048, 2048), (0, 0, 0, 0))
        for index, name in enumerate(names):
            x = index * 2
            blocks.append(
                f"  - name: {name}\n"
                "    outer:\n      serializedVersion: 2\n"
                f"      x: {x}\n      y: 0\n      width: 2\n      height: 2\n"
                "    inner:\n      serializedVersion: 2\n"
                f"      x: {x}\n      y: 0\n      width: 2\n      height: 2\n"
            )
            color = (index, 255 - index, index * 7 % 256, 255)
            for px in range(x, x + 2):
                for py in range(2):
                    atlas.putpixel((px, py), color)
        prefab_bytes = ("sprites:\n" + "".join(blocks) + "  - name: other\n").encode("utf-8")
        atlas_file = root / "Texture2D" / "UI_common_2.png"
        atlas.save(atlas_file, format="PNG")
        atlas_bytes = atlas_file.read_bytes()
        (root / "GameObject" / "UI_common_2.prefab").write_bytes(prefab_bytes)
        with mock.patch.object(admin_preview, "_PREFAB_HASH", hashlib.sha256(prefab_bytes).hexdigest()), \
                mock.patch.object(admin_preview, "_ATLAS_HASH", hashlib.sha256(atlas_bytes).hexdigest()):
            for attribute in range(5):
                with self.subTest(attribute=attribute):
                    result = admin_preview.attribute_icon(root, attribute)
                    with Image.open(io.BytesIO(result)) as image:
                        self.assertEqual(image.size, (2, 2))
                        self.assertEqual(image.getpixel((0, 0)),
                                         (20 + attribute, 255 - (20 + attribute), (20 + attribute) * 7 % 256, 255))

    def test_attribute_icon_rejects_unknown_missing_and_unverified_sources(self):
        with self.assertRaises(LookupError):
            admin_preview.attribute_icon(Path(self.directory.name), 5)
        with self.assertRaises(LookupError):
            admin_preview.attribute_icon(Path(self.directory.name), True)
        with self.assertRaisesRegex(admin_preview.PreviewError, "atlas_missing"):
            admin_preview.attribute_icon(None, 0)
        root = Path(self.directory.name) / "bad-atlas"
        (root / "GameObject").mkdir(parents=True)
        (root / "Texture2D").mkdir()
        (root / "GameObject" / "UI_common_2.prefab").write_bytes(b"bad")
        (root / "Texture2D" / "UI_common_2.png").write_bytes(b"bad")
        with self.assertRaisesRegex(admin_preview.PreviewError, "atlas_invalid"):
            admin_preview.attribute_icon(root, 0)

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
        with mock.patch.object(admin_preview, "_resident_call",
                               side_effect=admin_preview.PreviewError("decode_guard_unavailable")):
            with self.assertRaisesRegex(admin_preview.PreviewError, "decode_guard_unavailable"):
                admin_preview._run_decoder(b"fixture", "No_1")
        with mock.patch.object(admin_preview, "_resident_call",
                               side_effect=admin_preview.PreviewError("decode_limit_exceeded")):
            with self.assertRaisesRegex(admin_preview.PreviewError, "decode_limit_exceeded"):
                admin_preview._run_decoder(b"fixture", "No_1")

    def test_resident_worker_guard_failure_and_timeout_are_real(self):
        guard = admin_preview._ResidentWorker([sys.executable, "-c", "import sys; sys.exit(3)"])
        try:
            with self.assertRaisesRegex(admin_preview.PreviewError, "decode_guard_unavailable"):
                guard.start()
        finally:
            guard.close()

        script = (
            "import struct,sys,time;"
            "sys.stdout.buffer.write(struct.pack('>IB',1,0));"
            "sys.stdout.buffer.flush();time.sleep(5)")
        slow = admin_preview._ResidentWorker([sys.executable, "-c", script])
        try:
            slow.start()
            with self.assertRaisesRegex(admin_preview.PreviewError, "decode_limit_exceeded"):
                slow.call(0, "No_1", b"fixture", timeout=0.05)
        finally:
            slow.close()

    def test_fast_png_encoder_preserves_pixels(self):
        preview_worker._prewarm_fast_encoder()
        for mode, color in (("RGBA", (10, 20, 30, 40)), ("RGB", (1, 2, 3)),
                            ("L", (7,)), ("LA", (7, 8))):
            with self.subTest(mode=mode):
                image = Image.new(mode, (3, 2), color)
                png = preview_worker._encode_png(image)
                self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
                with Image.open(io.BytesIO(png)) as decoded:
                    self.assertEqual(decoded.mode, mode)
                    self.assertEqual(decoded.tobytes(), image.tobytes())

    def test_resident_worker_decodes_synthetic_bundle(self):

        admin_preview.prewarm()
        png = admin_preview._run_decoder(fixture(28), "demo")
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        with Image.open(io.BytesIO(png)) as image:
            self.assertEqual(image.size, (1, 1))

    def test_metadata_symlink_outside_runtime_is_rejected(self):
        outside = Path(self.directory.name).parent / "outside-metadata"
        original_resolve = Path.resolve
        def resolve(path, *args, **kwargs):
            return outside if path == self.metadata else original_resolve(path, *args, **kwargs)
        with mock.patch.object(Path, "resolve", resolve):
            with self.assertRaisesRegex(admin_preview.PreviewError, "metadata_missing"):
                admin_preview.character_image(self.catalog, {"model_id": 1}, "portrait", self.metadata)
