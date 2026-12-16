import io
import unittest
from types import SimpleNamespace
from unittest import mock

from PIL import Image

from admin import bundle_editor as editor


class BundleEditorTests(unittest.TestCase):
    def test_rejects_bad_bundle_and_metadata(self):
        for data in ("../file", b"", b"x" * 16, b"UnityFS\0" + b"x" * 16):
            with self.subTest(data=data), self.assertRaises(editor.BundleError):
                editor.inspect_bundle(data)

    def test_rejects_invalid_identifiers_and_text(self):
        for path_id in (True, "1", None):
            with self.assertRaisesRegex(editor.BundleError, "identifier"):
                editor._object([], path_id, "TextAsset")
        for value in (b"bytes", "nul\0text", "\ud800"):
            with self.assertRaises(editor.BundleError):
                editor.edit_text(b"", 1, value)

    def test_rejects_sprite_and_shared_texture_bundles(self):
        png = io.BytesIO()
        Image.new("RGBA", (1, 1)).save(png, format="PNG")
        for types in (("Texture2D", "Sprite"), ("Texture2D", "Texture2D"),
                      ("Texture2D", "Material")):
            objects = [SimpleNamespace(type=SimpleNamespace(name=name)) for name in types]
            with self.subTest(types=types), mock.patch.object(editor, "_environment", return_value=(None, objects)):
                with self.assertRaisesRegex(editor.BundleError, "shared textures"):
                    editor.edit_texture(b"", 1, png.getvalue())

    def test_rejects_invalid_png(self):
        with self.assertRaisesRegex(editor.BundleError, "PNG"):
            editor.edit_texture(b"", 1, b"not a PNG")

    def test_rejects_modification_of_other_objects(self):
        first = SimpleNamespace(path_id=1, type=SimpleNamespace(name="TextAsset"),
                                get_raw_data=lambda: b"original")
        second = SimpleNamespace(path_id=2, type=SimpleNamespace(name="AssetBundle"),
                                 get_raw_data=lambda: b"unchanged")
        tampered = SimpleNamespace(path_id=2, type=SimpleNamespace(name="AssetBundle"),
                                   get_raw_data=lambda: b"changed")
        file = SimpleNamespace(save=lambda **kwargs: b"result")
        with mock.patch.object(editor, "_environment", return_value=(None, [first, tampered])):
            with self.assertRaisesRegex(editor.BundleError, "unmodified"):
                editor._save(SimpleNamespace(file=file), [first, second], 1)

    def test_texture_dimensions_cannot_change(self):
        png = io.BytesIO()
        Image.new("RGBA", (1, 1)).save(png, format="PNG")
        texture = SimpleNamespace(m_StreamData=None, m_Width=2, m_Height=2)
        obj = SimpleNamespace(path_id=1, type=SimpleNamespace(name="Texture2D"),
                              read=lambda: texture)
        with mock.patch.object(editor, "_environment", return_value=(None, [obj])):
            with self.assertRaisesRegex(editor.BundleError, "dimensions"):
                editor.edit_texture(b"", 1, png.getvalue())

    def test_output_is_new_and_never_overwrites_or_uses_paths_in_name(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.assetbundle"
            source.write_bytes(b"source bundle data")
            output = editor.write_new_output(root, "edited.assetbundle", b"edited bundle data", source)
            self.assertEqual(output.read_bytes(), b"edited bundle data")
            self.assertEqual(source.read_bytes(), b"source bundle data")
            with self.assertRaisesRegex(editor.BundleError, "already exists"):
                editor.write_new_output(root, "edited.assetbundle", b"different bundle data", source)
            with self.assertRaisesRegex(editor.BundleError, "filename"):
                editor.write_new_output(root, "..\\source.assetbundle", b"edited bundle data", source)
            with self.assertRaisesRegex(editor.BundleError, "replace the source"):
                editor.write_new_output(root, "source.assetbundle", b"edited bundle data", source)
