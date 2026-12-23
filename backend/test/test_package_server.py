import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from tools import package_server


class PackageTests(unittest.TestCase):
    def test_runtime_allowlist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = "resource/UI/img_character/texture_char/No_1.assetbundle"
            excluded = {"private/mysql-password.txt", "original-cipher.key", "original-signature.key",
                        "private/requests.jsonl", "resource-versions.json", "users.sqlite",
                        "resource/UI/notes.txt", "resource/other/file.assetbundle", "admin-lan-host.txt"}
            for name in excluded | {bundle}:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            files = set(package_server.runtime_files(root))
            self.assertFalse(files & excluded)
            self.assertIn(bundle, files)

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
                self.assertFalse(any(name.endswith(".sqlite") or name.startswith("backend/test/")
                                     for name in package.namelist()))
                package.extractall(deployed)
            result = subprocess.run([sys.executable, "-E", "-P", "-B", str(deployed / "backend/main.py")],
                                    cwd=root, capture_output=True, timeout=30)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"MySQL required: missing runtime/private/mysql.enabled", result.stderr)
            self.assertTrue((deployed / "runtime").is_dir())
            self.assertFalse((root / "runtime").exists())
