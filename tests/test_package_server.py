import ast
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from tools import package_server


class PackageTests(unittest.TestCase):
    def test_request_handlers_leave_database_access_to_game(self):
        for package in ("client", "admin", "web"):
            for path in (package_server.ROOT / "src" / package).rglob("*.py"):
                for node in ast.walk(ast.parse(path.read_bytes())):
                    if isinstance(node, ast.ImportFrom):
                        if node.module == "database.core" and all(a.name == "StorageError" for a in node.names):
                            continue
                        names = [node.module or ""]
                    elif isinstance(node, ast.Import):
                        names = [a.name for a in node.names]
                    else:
                        continue
                    with self.subTest(path=path.name, line=node.lineno):
                        self.assertNotIn("database", {name.split(".")[0] for name in names})

    def test_game_uses_data_operations_instead_of_tables_and_statements(self):
        forbidden = {"sqlalchemy", "pymysql", "database.tables", "database.access", "database.mysql_store",
                     "database.core.connect", "database.core.session"}
        calls = {"connect", "session", "reader", "execute", "executemany", "fetch", "fetchone", "fetchall",
                 "change_many", "replace_all", "cursor", "commit", "rollback", "begin", "sync", "add_all"}
        for path in (package_server.ROOT / "src" / "game").rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_bytes())):
                if isinstance(node, ast.ImportFrom):
                    names = [f"{node.module}.{alias.name}" for alias in node.names]
                elif isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.Attribute) and node.attr in {"connection", "__table__"}:
                    self.fail(f"{path.name}:{node.lineno} accesses {node.attr}")
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr in calls:
                        self.fail(f"{path.name}:{node.lineno} calls {node.func.attr}")
                    continue
                else:
                    continue
                for name in names:
                    self.assertFalse(any(name == key or name.startswith(key + ".") for key in forbidden),
                                     f"{path.name}:{node.lineno} imports {name}")

    def test_storage_does_not_define_game_state_keys(self):
        prefixes = ("bank.canceled.", "item.applied.", "bill:", "meal.", "mail.character.")
        for path in (package_server.ROOT / "src" / "database").rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_bytes())):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    self.assertFalse(node.value.startswith(prefixes), f"{path.name}:{node.lineno}")

    def test_game_loads_without_http_client_or_admin(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / "release.zip"
            with patch.object(package_server, "runtime_files", return_value=()):
                package_server.build(archive)
            with ZipFile(archive) as package:
                self.assertEqual({name for name in package.namelist()
                                  if name.startswith("game/") and not name.endswith(".py")},
                                 {"game/LICENSE", "game/requirements.txt"})
                for name in package.namelist():
                    if name.startswith(("game/", "database/", "resources/")):
                        package.extract(name, folder)
            result = subprocess.run([sys.executable, "-E", "-B", "-c", """
import database, importlib, pkgutil, sys
for module in pkgutil.walk_packages(database.__path__, "database."):
    importlib.import_module(module.name)
assert not {"game", "admin", "host", "client", "web"}.intersection(sys.modules)
import game
for module in pkgutil.walk_packages(game.__path__, "game."):
    importlib.import_module(module.name)
assert not {"admin", "host", "client", "web", "http.server"}.intersection(sys.modules)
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
                                 {"game", "database", "admin", "host", "resources", "web", "client", "server.py", "tools"})
                self.assertEqual({name for name in package.namelist() if name.startswith("tools/")}, {
                    "tools/directus_avatars.py", "tools/directus_characters.py",
                    "tools/render_avatars.py", "tools/pazuani-avatar-sync.service",
                })
                self.assertFalse(any(Path(name).name in {
                    "seed.json", "mysql_definitions.py", "initial_data.py", "init.bat",
                    "copy_preview_assets.py", "tutorial_fixture.py", "skill_presets.py", "definition_import.py",
                } for name in package.namelist()))
                for entry in ("game/requirements.txt",
                              "client/service.py", "client/wire_protocol.py", "resources/resource_catalog.py",
                              "web/account_handler.py", "web/news/index.html", "host/__main__.py",
                              "database/tables.py", "database/mysql_store.py",
                              "admin/directus/directus-extension-pazuani-module/index.js",
                              "admin/directus/directus-extension-pazuani-hook/index.js",
                              "admin/directus/directus-extension-pazuani-module/players.js",
                              "admin/directus/directus-extension-pazuani-module/operations.js",
                              "admin/directus/directus-extension-pazuani-module/pools.js",
                              "admin/directus/directus-extension-pazuani-models/index.js",
                              "admin/directus/directus-extension-pazuani-interface/index.js",
                              "admin/directus/directus-extension-pazuani-endpoint/package.json"):
                    self.assertIn(entry, package.namelist())
                self.assertFalse(any(name.startswith("admin/frontend/") for name in package.namelist()))
                package.extractall(deployed)
            for action in ([], ["check", "--runtime", str(root / "state")]):
                result = subprocess.run([sys.executable, "-E", "-B", str(deployed / "server.py"), *action],
                                        cwd=root, capture_output=True, timeout=30)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"listeners.json", result.stderr)
            self.assertFalse((root / "runtime").exists())
            self.assertFalse((root / "state").exists())
