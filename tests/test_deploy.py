import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import deploy, ubuntu_install as remote


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_ssh(self):
        self.assertEqual(deploy.ssh_args("ssh://root@example.org:2200")[-3:],
                         ["-p", "2200", "root@example.org"])
        self.assertEqual(deploy.ssh_args("my_host")[-1], "my_host")
        for name in ("-oProxyCommand=test", "bad;host", "a:0", "ssh://user:password@host", "a:65536"):
            with self.assertRaises(ValueError):
                deploy.ssh_args(name)

    def test_direct_service(self):
        remote.validate_host("game.example.org")
        self.assertIn("AmbientCapabilities=CAP_NET_BIND_SERVICE", remote.SERVICE)
        self.assertIn("User=pazuani", remote.SERVICE)
        self.assertIn("--runtime /srv/pazuani/runtime", remote.SERVICE)
        for name in ("bad;return", "a/b", "game\n", "*.example.org", ""):
            with self.assertRaises(ValueError):
                remote.validate_host(name)

    def test_full_exchange_with_only_changed_file(self):
        previous = self.root / "previous"
        (previous / "game").mkdir(parents=True)
        (previous / "game/old").touch()
        (previous / "game/same").write_bytes(b"same")
        (previous / "game/changed").write_bytes(b"123")
        entries = {}
        for name, data in (("same", b"same"), ("changed", b"456")):
            path = self.root / name
            path.write_bytes(data)
            entries["game/" + name] = path, len(data), hashlib.sha256(data).hexdigest()
        receiver = """
import sys,json
from pathlib import Path
s=sys.stdin.buffer
exec(s.read(int(s.readline())), globals())
host, manifest = json.loads(s.readline())
stage(Path('previous'), Path('new'), manifest, s, sys.stdout.buffer)
assert not s.read()
"""
        with subprocess.Popen([sys.executable, "-I", "-c", "__name__='test'\n" + receiver],
                              cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            deploy.upload(proc, "example.org", entries)
            self.assertEqual(proc.wait(timeout=10), 0)
        self.assertTrue((previous / "game/same").samefile(self.root / "new/game/same"))
        self.assertEqual((self.root / "new/game/changed").read_bytes(), b"456")
        self.assertEqual((previous / "game/changed").read_bytes(), b"123")
        self.assertFalse((self.root / "new/game/old").exists())

    def test_reject_invalid_files(self):
        for i, (name, data, error) in enumerate([
                ("game/../state", b"", ValueError), ("runtime/private", b"", ValueError),
                ("server.py", b"", EOFError), ("server.py", b"x", ValueError)]):
            with self.assertRaises(error):
                remote.stage(None, self.root / str(i), {name: (1, "invalid")},
                             io.BytesIO(data), io.BytesIO())

    def test_restore_on_failed_health(self):
        unit = self.root / "unit"
        unit.write_bytes(b"old service")
        with patch.multiple(remote, UNIT=unit), patch.object(remote, "run") as run, \
                patch.object(remote, "switch") as switch, patch.object(remote, "health", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                remote.activate("previous", "new", "example.org")
            self.assertEqual([c.args[0] for c in switch.call_args_list], ["new", "previous"])
            run.assert_any_call("systemctl", "restart", "pazuani", check=False)
        self.assertEqual(unit.read_bytes(), b"old service")
