import tempfile
import unittest
from pathlib import Path
from resources.bundle_cache import BundleCache
from resources.resource_catalog import load_runtime_catalog, ROOT_PATH


class DynamicCache(unittest.TestCase):
    def test_public_downloads_include_only_supported_assets_and_track_changes(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        names = ["UI/img_stage/texture_stage/bg_No_107", "UI/img_gacha/UI_stepupgacha_02",
                 "UI/img_home_bg/home_bg06", "UI/img_loginBonus/loginBonus_up_01",
                 "UI/img_newtitle/UI_newtitle_BG_004", "UI/img_kakeracharacter/character_01",
                 "QuestMap/map_001", "QuestMap/map_050"]
        excluded = ["QuestMap/map_051", "QuestMap/map_002", "UI/img_gacha/UI_other",
                    "UI/img_character/texture_char/No_42", "Event/xml/xml_Event_000001"]
        for name in names + excluded + ["UI/start"]:
            file = root / "resource" / (name + ".assetbundle")
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"raw")
        (root / "AssetListTutorial.txt").write_text("0,UI/start,1\n")
        (root / "AssetList.txt").write_text("0,UI/start,1\n134217728,QuestMap/map_002,0\n"
                                            "16384,UI/img_stage/texture_stage/bg_No_107,1\n")
        for revision in (0, 1):
            if revision:
                (root / "resource/QuestMap/map_050.assetbundle").write_bytes(b"new")
            _, catalog = load_runtime_catalog(root)
            self.assertTrue(catalog.preload_quest_maps)
            self.assertEqual(catalog.manifests[ROOT_PATH + "/AssetListTutorial.txt"], b"0,UI/start,1,0,3\n")
            rows = [row.split(",") for row in catalog.manifests[ROOT_PATH + "/AssetList_android.txt"].decode().splitlines()]
            self.assertCountEqual([r[1] for r in rows], names + ["UI/start"])
            for row in rows:
                self.assertEqual(row[2:], ["1", str(revision if row[1] == names[-1] else 0), "3"])

    def test_stock_is_independent_of_recent_download_limit_and_device(self):
        rows = {str(i): f"{i}\n".encode() for i in range(300)}
        cache = BundleCache(rows)
        token = cache.issue("u", "d", rows)
        cookie = "bundle=" + token
        for path in rows:
            cache.record(cookie, path)
        self.assertEqual(cache.extend(cookie, b""), b"".join(rows.values()))
        self.assertEqual(cache.extend("bundle=" + cache.issue("v", "d"), b""), b"")
        self.assertEqual(cache.issue("u", "d", ["0"]), token)
        self.assertEqual(cache.extend(cookie, b"").splitlines()[:2], [b"0", b"44"])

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
