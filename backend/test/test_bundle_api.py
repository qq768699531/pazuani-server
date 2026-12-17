import base64
import io
import json
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from PIL import Image

from admin import bundle_api, bundle_editor, preview
from resource_catalog import ROOT_PATH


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


class BundleApiTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        preview.shutdown()

    def setUp(self):
        bundle_api._clear_caches()
        self.addCleanup(bundle_api._clear_caches)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        self.path = root / "demo.assetbundle"
        self.catalog = SimpleNamespace(configured=True, source_root=root,
                                       files={ROOT_PATH + "/Android/demo.assetbundle": self.path})

    def call(self, **payload):
        return bundle_api.handle(self.catalog, None, payload, json.dumps(payload).encode())

    def test_catalog_only(self):
        with self.assertRaises(LookupError):
            self.call(action="inspect", file="../demo.assetbundle")
        with self.assertRaises(ValueError):
            self.call(action="export", file=self.path.name, output="other")

    def test_inspect_and_preview_are_cached_until_file_changes(self):
        self.path.write_bytes(fixture(28))
        payload = {"action": "inspect", "file": self.path.name}
        raw = json.dumps(payload).encode()
        original_call = preview._resident_call
        with mock.patch.object(preview, "_resident_call", wraps=original_call) as worker:
            first = bundle_api.handle(self.catalog, None, payload, raw)
            second = bundle_api.handle(self.catalog, None, payload, raw)
            self.assertEqual(first, second)
            item, = first["objects"]
            selection = dict(file=self.path.name, revision=first["revision"], id=item["id"], type=item["type"])
            preview_payload = dict(selection, action="preview")
            preview_raw = json.dumps(preview_payload).encode()
            rendered = bundle_api.handle(self.catalog, None, preview_payload, preview_raw)
            repeated = bundle_api.handle(self.catalog, None, preview_payload, preview_raw)
            self.assertEqual(rendered, repeated)
            self.assertEqual(worker.call_count, 2)

            self.path.write_bytes(fixture(49))
            changed = bundle_api.handle(self.catalog, None, payload, raw)
            self.assertNotEqual(changed["revision"], first["revision"])
            self.assertEqual([row["type"] for row in changed["objects"]], ["TextAsset"])
            with self.assertRaisesRegex(ValueError, "变化"):
                bundle_api.handle(self.catalog, None, preview_payload, preview_raw)
            self.assertEqual(worker.call_count, 3)

    def test_type7_wrapper_is_unwrapped_before_worker_processing(self):
        original = fixture(28)
        header, rest = original[:29], original[29:]
        self.path.write_bytes(struct.pack("<4I", 1, 7, 0x5E8310FA, 17) + rest)
        metadata = self.path.parent / "metadata"
        metadata.write_bytes(b"fixture")
        payload = {"action": "inspect", "file": self.path.name}
        raw = json.dumps(payload).encode()
        with mock.patch.object(preview, "_header", return_value=header):
            info = bundle_api.handle(self.catalog, metadata, payload, raw)
            item, = info["objects"]
            selection = dict(file=self.path.name, revision=info["revision"], id=item["id"], type=item["type"])
            preview_payload = dict(selection, action="preview")
            preview_raw = json.dumps(preview_payload).encode()
            rendered = bundle_api.handle(self.catalog, metadata, preview_payload, preview_raw)
            self.assertTrue(rendered["png"])
            png = io.BytesIO()
            Image.new("RGBA", (1, 1), "blue").save(png, "PNG")
            export_payload = dict(selection, action="export", replacement=base64.b64encode(png.getvalue()).decode())
            output = bundle_api.handle(self.catalog, metadata, export_payload, json.dumps(export_payload).encode())
            self.assertTrue(output.startswith(b"UnityFS\0"))
            restored = Image.open(io.BytesIO(bundle_editor.read_texture(output, int(item["id"]))))
            self.assertEqual(restored.getpixel((0, 0)), (0, 0, 255, 255))
        self.path.write_bytes(struct.pack("<4I", 1, 7, 0x5E8310FA, 9999) + rest)
        with mock.patch.object(preview, "_header", return_value=header):
            with self.assertRaisesRegex(ValueError, "包装格式"):
                bundle_api.handle(self.catalog, metadata, payload, raw)

    def test_worker_failure_is_not_cached(self):
        self.path.write_bytes(fixture(28))
        payload = {"action": "inspect", "file": self.path.name}
        raw = json.dumps(payload).encode()
        original = bundle_api._run_worker

        def run_once_failing(*args):
            if run_once_failing.calls == 0:
                run_once_failing.calls += 1
                return SimpleNamespace(returncode=1, stdout=b"")
            return original(*args)

        run_once_failing.calls = 0
        with mock.patch.object(bundle_api, "_run_worker", side_effect=run_once_failing) as worker:
            with self.assertRaisesRegex(ValueError, "无法处理"):
                bundle_api.handle(self.catalog, None, payload, raw)
            result = bundle_api.handle(self.catalog, None, payload, raw)
            self.assertEqual(len(result["objects"]), 1)
            bundle_api.handle(self.catalog, None, payload, raw)
            self.assertEqual(worker.call_count, 2)

    def test_roundtrip(self):
        for kind in (49, 28):
            with self.subTest(kind=kind):
                original = fixture(kind)
                self.path.write_bytes(original)
                file, = self.call(action="list")["files"]
                info = self.call(action="inspect", file=file)
                item, = info["objects"]
                self.assertEqual(item["id"], str(2**54 + 1))
                selection = dict(file=file, revision=info["revision"], id=item["id"], type=item["type"])
                before = self.call(action="preview", **selection)
                if kind == 49:
                    self.assertEqual(before["text"], "test")
                    replacement = "新文本"
                else:
                    self.assertTrue(before["png"])
                    png = io.BytesIO()
                    Image.new("RGBA", (1, 1), "red").save(png, "PNG")
                    replacement = base64.b64encode(png.getvalue()).decode()
                output = self.call(action="export", replacement=replacement, **selection)
                if kind == 49:
                    self.assertEqual(bundle_editor.read_text(output, int(item["id"])), replacement)
                else:
                    image = bundle_editor.read_texture(output, int(item["id"]))
                    self.assertEqual(Image.open(io.BytesIO(image)).getpixel((0, 0)), (255, 0, 0, 255))
                self.assertEqual(self.path.read_bytes(), original)
                self.path.write_bytes(output)
                with self.assertRaisesRegex(ValueError, "变化"):
                    self.call(action="export", replacement=replacement, **selection)
