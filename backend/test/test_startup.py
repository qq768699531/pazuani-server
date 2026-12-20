import http.client
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from contextlib import closing, contextmanager


class StartupTest(unittest.TestCase):
    @staticmethod
    def _get(port, path):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def _wait_for_news(self, process, port):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if process.poll() is not None:
                self.fail(f"service exited before listening: {process.stderr.read()!r}")
            try:
                status, body = self._get(port, "/news")
                self.assertEqual(status, 200)
                return body
            except (ConnectionRefusedError, TimeoutError):
                time.sleep(0.05)
        self.fail("service did not start listening")

    @contextmanager
    def _running_server(self, runtime):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server_dir = Path(__file__).resolve().parents[1]
        command = [sys.executable, "-B", "-c",
                   "import sys; sys.path.insert(0, sys.argv[1]); import main; "
                   "main.main(sys.argv[2], int(sys.argv[3]))", str(server_dir), str(runtime), str(port)]
        with subprocess.Popen(command, cwd=server_dir, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as process:
            try:
                yield port, self._wait_for_news(process, port)
            finally:
                if process.poll() is None:
                    process.terminate()

    def test_fresh_runtime_starts_without_database_keys_or_resource_files(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / "runtime"
            with self._running_server(runtime) as (port, _):
                self.assertEqual(self._get(port, "/~app03/v63000/request_app_version.php")[0], 503)
                self.assertEqual(self._get(port, "/~app03/AssetBundles/v63000/AssetList_android.txt")[0], 404)
                self.assertEqual(self._get(port, "/unknown")[0], 404)
                self.assertTrue((runtime / "users.sqlite").is_file())
                self.assertTrue((runtime / "definitions.sqlite").is_file())
                self.assertFalse((runtime / "original-cipher.key").exists())
                self.assertFalse((runtime / "original-signature.key").exists())

    def test_unified_entry_serves_news_resources_and_preserves_saves(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / "runtime"
            assets = runtime / "resource"
            (assets / "UI").mkdir(parents=True)
            (assets / "UI" / "sample.assetbundle").write_bytes(b"isolated resource")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            db = runtime / "users.sqlite"
            with self._running_server(runtime) as (port, news):
                self.assertIn("ローカル実装".encode(), news)
                status, body = self._get(port, "/~app03/AssetBundles/v63000/AssetList_android.txt")
                self.assertEqual(status, 200)
                self.assertIn(b"UI/sample", body)
                self.assertEqual(self._get(port, "/~app03/v63000/request_app_version.php")[0], 503)
                self.assertTrue(db.is_file())
                self.assertTrue((runtime / "definitions.sqlite").is_file())
                with closing(sqlite3.connect(db)) as connection, connection:
                    connection.execute("INSERT INTO player_saves VALUES (?, ?)", ("signed-user", 42))
            with self._running_server(runtime), closing(sqlite3.connect(db)) as connection:
                self.assertEqual(connection.execute(
                    "SELECT character_id FROM player_saves WHERE user_id = ?", ("signed-user",)
                ).fetchone(), (42,))


if __name__ == "__main__":
    unittest.main()
