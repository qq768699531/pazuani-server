import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from tools import package_server


class PackageTests(unittest.TestCase):
    def test_game_loads_without_management_or_host(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / "release.zip"
            with patch.object(package_server, "runtime_files", return_value=()):
                package_server.build(archive)
            with ZipFile(archive) as package:
                for name in package.namelist():
                    if name.startswith(("game/", "database/")):
                        self.assertNotIn("admin", Path(name).parts)
                        package.extract(name, folder)
            result = subprocess.run([sys.executable, "-E", "-B", "-c", """
import game, importlib, pkgutil, sys
for module in pkgutil.walk_packages(game.__path__, "game."):
    importlib.import_module(module.name)
assert not {"admin", "host"}.intersection(sys.modules)
"""], cwd=folder, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_runtime_allowlist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = "resource/UI/img_character/texture_char/No_1.assetbundle"
            excluded = {"private/mysql-password.txt", "original-cipher.key", "original-signature.key",
                        "private/requests.jsonl", "resource-versions.json", "backup.sql",
                        "resource/UI/notes.txt", "resource/other/file.assetbundle", "private/listeners.json"}
            for name in excluded | {bundle}:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            files = set(package_server.runtime_files(root))
            self.assertFalse(files & excluded)
            self.assertIn(bundle, files)

    def test_release_contains_runnable_directus_avatar_sync(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / "release.zip"
            with patch.object(package_server, "runtime_files", return_value=()):
                package_server.build(archive)
            with ZipFile(archive) as package:
                package.extractall(folder)
            result = subprocess.run([sys.executable, "-E", "-B", "-m", "tools.directus_avatars", "--help"],
                                    cwd=folder, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b"--sync", result.stdout)

    def test_relocated_entry_requires_only_target_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "server.zip"
            deployed = root / "moved server"
            with patch.object(package_server, "runtime_files", return_value=()):
                package_server.build(archive)
                with self.assertRaises(FileExistsError):
                    package_server.build(archive)
            with ZipFile(archive) as package:
                self.assertFalse(any("directus-extension-pazuani-layout/" in f for f in package.namelist()))
                self.assertFalse(any(name.startswith("tests/")
                                     for name in package.namelist()))
                self.assertEqual({name.split("/")[0] for name in package.namelist()},
                                 {"game", "database", "admin", "host", "server.py", "tools"})
                for entry in ("database/seed.json", "game/normal_campaign.json", "game/requirements.txt",
                              "host/__main__.py", "admin/statements.sql", "database/mysql_store.py",
                              "admin/directus/directus-extension-pazuani-module/index.js",
                              "admin/directus/directus-extension-pazuani-hook/index.js",
                              "admin/directus/directus-extension-pazuani-players/index.js",
                              "admin/directus/directus-extension-pazuani-operations/index.js",
                              "admin/directus/directus-extension-pazuani-models/index.js",
                              "admin/directus/directus-extension-pazuani-interface/index.js",
                              "admin/directus/directus-extension-pazuani-endpoint/package.json"):
                    self.assertIn(entry, package.namelist())
                self.assertFalse(any(name.startswith("admin/frontend/") for name in package.namelist()))
                self.assertNotIn("game/skill_research.py", package.namelist())
                package.extractall(deployed)
            for action in ([], ["check", "--runtime", str(root / "state")]):
                result = subprocess.run([sys.executable, "-E", "-B", str(deployed / "server.py"), *action],
                                        cwd=root, capture_output=True, timeout=30)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"listeners.json", result.stderr)
            self.assertFalse((root / "runtime").exists())
            self.assertFalse((root / "state").exists())
