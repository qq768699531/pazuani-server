import tempfile
import unittest
from pathlib import Path
from resources.resource_catalog import load_runtime_catalog, ROOT_PATH


class DynamicCache(unittest.TestCase):
    def test_restart_and_revision(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        name = "UI/img_character/texture_char/No_42"
        file = root / "resource" / (name + ".assetbundle")
        file.parent.mkdir(parents=True)
        (root / "resource/UI/base.assetbundle").write_bytes(b"ui")
        for title in ("AssetList", "AssetListTutorial"):
            (root / (title + ".txt")).write_text("0,UI/base,1\n")
        path = ROOT_PATH + "/Android/" + name + ".assetbundle"
        for version in (0, 1):
            file.write_bytes(bytes([version]))
            _, catalog = load_runtime_catalog(root)
            cache = catalog.cache
            key = cache.issue("u", "d")
            cookie = "bundle=" + key
            cache.record(cookie, path)
            cache.record(cookie, path)
            self.assertEqual(key, cache.issue("u", "d"))
            row = f"0,{name},1,{version},1\n".encode()
            manifest = catalog.manifests[ROOT_PATH + "/AssetList_android.txt"]
            self.assertEqual(cache.extend(cookie, manifest).count(row), 1)
            if not version:
                self.assertNotIn(row, cache.extend("bundle=" + cache.issue("u", "other"), manifest))
                self.assertNotIn(row, cache.extend("", manifest))
