import base64
import io
import json
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from admin import bundle_api, bundle_editor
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
    def setUp(self):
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
