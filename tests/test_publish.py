"""Exercise release transactions in a disposable production layout."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import publish_remote as remote


class StartupTests(unittest.TestCase):
    @patch.object(remote, "system")
    @patch.object(remote.time, "sleep")
    @patch.object(remote.urllib.request, "urlopen")
    def test_slow_start_still_checks_both_hosts(self, request, sleep, system):
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = b"ready"

        def probe(url, timeout):
            if sleep.call_count < 18:
                raise OSError("502 Bad Gateway")
            response.url = url
            return response

        request.side_effect = probe
        remote.healthy({"/version": b"ready"}, starting=True)
        self.assertEqual(request.call_count, 20)
        system.assert_called_once_with("is-active", *remote.SERVICES)
        request.side_effect = OSError("502 Bad Gateway")
        with self.assertRaises(OSError):
            remote.healthy({"/version": b"ready"}, starting=True)


class PublishTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.current = self.base / "current"
        self.assets = self.current / "game/assets"
        self.assets.mkdir(parents=True)
        (self.assets / "asset").write_bytes(b"keep")
        self.extension = "example/index.js"
        self.live = self.base / "directus/extensions" / self.extension
        self.live.parent.mkdir(parents=True)
        self.live.write_bytes(b"old")
        self.files = {"server.py": b"pass\n", remote.EXT + self.extension: b"old"}
        for name, data in self.files.items():
            path = self.current / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.old = remote.inventory(self.current, True)
        self.files.update({"server.py": b"print(1)", remote.EXT + self.extension: b"new"})
        self.system = self.enterContext(patch.object(remote, "system"))
        self.health = self.enterContext(patch.object(remote, "healthy"))
        self.enterContext(patch.object(remote, "probes", return_value={}))

    def release(self, check=False):
        with ZipFile(io.BytesIO(), "w") as archive:
            archive.comment = json.dumps(dict(check=check, baseline=self.old, revision="abc")).encode()
            for name, data in self.files.items():
                archive.writestr(name, data)
            remote.publish(self.base, archive)

    def test_preview_then_switch_and_repeat(self):
        self.release(True)
        self.system.assert_not_called()
        self.assertFalse(list(self.base.glob("release-*")))
        self.release()
        self.assertEqual(self.live.read_bytes(), b"new")
        self.assertEqual((self.assets / "asset").read_bytes(), b"keep")
        self.assertEqual((self.current / "server.py").read_bytes(), b"print(1)")
        self.assertEqual(next(self.base.glob("release-*/previous/server.py")).read_bytes(), b"pass\n")
        self.system.reset_mock()
        self.release()
        self.system.assert_not_called()

    def test_dependency_change_checks_installed_versions_before_restart(self):
        self.files["game/requirements.txt"] = b"PyMySQL[rsa]==1.2.4\nSQLAlchemy==2.0.59\n"
        with patch.object(remote, "version", side_effect={"PyMySQL": "1.2.4", "SQLAlchemy": "2.0.1"}.__getitem__):
            with self.assertRaisesRegex(RuntimeError, "SQLAlchemy"):
                self.release()
            self.system.assert_not_called()
        with patch.object(remote, "version", side_effect={"PyMySQL": "1.2.4", "SQLAlchemy": "2.0.59"}.__getitem__):
            self.release()
        self.assertEqual((self.current / "game/requirements.txt").read_bytes(), self.files["game/requirements.txt"])

    def test_move_client_and_http_out_of_game(self):
        old = self.current / "game/service.py"
        old.write_bytes(b"pass")
        self.old = remote.inventory(self.current, True)
        for module in ("client/service.py", "web/account_handler.py", "resources/resource_catalog.py"):
            self.files[module] = b"pass"
        self.release()
        self.assertFalse(old.exists())
        self.assertEqual(remote.inventory(self.current, True),
                         {name: remote.digest(body) for name, body in self.files.items()})

    def test_move_extensions_out_of_game(self):
        previous = self.current / "game" / remote.EXT
        previous.parent.mkdir(parents=True, exist_ok=True)
        (self.current / remote.EXT).rename(previous)
        self.old = remote.inventory(self.current, True)
        self.files["host/launcher.py"] = b"pass"
        self.release()
        self.assertEqual(self.live.read_bytes(), b"new")
        self.assertFalse(previous.exists())
        remote.verify(self.base, remote.inventory(self.current, True))

    def test_failed_health_restores_both_and_rechecks(self):
        self.health.side_effect = [None, RuntimeError("bad response"), None]
        with self.assertRaisesRegex(RuntimeError, "bad response"):
            self.release()
        remote.verify(self.base, self.old)
        self.assertFalse((self.base / "published.json").exists())
        self.assertEqual(self.health.call_count, 3)

    def test_drift_stops_before_restart(self):
        self.live.write_bytes(b"manual")
        with self.assertRaisesRegex(RuntimeError, "unexpected production"):
            self.release()
        self.system.assert_not_called()

    def test_switch_removes_seed_from_active_program(self):
        seed = self.current / "database/seed.json"
        seed.parent.mkdir()
        seed.write_bytes(b"{}")
        self.old = remote.inventory(self.current, True)
        self.release()
        self.assertFalse(seed.exists())
        self.assertEqual((self.assets / "asset").read_bytes(), b"keep")

    def test_custom_campaign_requires_import_before_switch(self):
        self.files["database/tables.py"] = b""
        runtime = self.base / "runtime"
        runtime.mkdir(exist_ok=True)
        (runtime / "battle_v63000.json").write_text("[]")
        with self.assertRaisesRegex(RuntimeError, "import"):
            self.release()
        self.system.assert_not_called()

    def test_missing_game_tables_stop_before_switch(self):
        self.files["database/tables.py"] = b""
        with patch.object(remote.subprocess, "check_output", return_value=b"0\n"):
            with self.assertRaisesRegex(RuntimeError, "game rules"):
                self.release()
        self.system.assert_not_called()
        remote.verify(self.base, self.old)

    def test_pending_sessions_rechecked_after_stop(self):
        self.files["game/battles.py"] = b"pass"
        with patch.object(remote.subprocess, "check_output", side_effect=[b"", b"raid_run 1"]):
            with self.assertRaisesRegex(RuntimeError, "pending sessions"):
                self.release()
        remote.verify(self.base, self.old)
        self.system.assert_called_with("start", "pazuani", "pazuani-directus")

    def test_no_runtime_or_traversal(self):
        for name in ("game/assets/config", "game/../other", "runtime/private/mysql.json"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.files[name] = b""
                self.release()
            del self.files[name]
        self.system.assert_not_called()
