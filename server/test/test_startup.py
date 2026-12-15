import http.client
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from contextlib import closing


class StartupTest(unittest.TestCase):
    def test_fresh_runtime_starts_without_database_keys_or_resource_files(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / "runtime"
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith("PAZUANI_")}
            env.update(PAZUANI_SERVER_RUNTIME=str(runtime), PAZUANI_SERVER_PORT=str(port),
                       PYTHONDONTWRITEBYTECODE="1")
            server_dir = Path(__file__).resolve().parents[1]
            process = subprocess.Popen(
                [sys.executable, "-B", str(server_dir / "main.py")],
                cwd=server_dir, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

            def response_status(path):
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                try:
                    connection.request("GET", path)
                    response = connection.getresponse()
                    status = response.status
                    response.read()
                    return status
                finally:
                    connection.close()

            try:
                deadline = time.monotonic() + 10
                while True:
                    if process.poll() is not None:
                        self.fail(f"fresh service exited: {process.stderr.read()!r}")
                    try:
                        for path, expected in (
                                ("/news", 200),
                                ("/~app03/v63000/request_app_version.php", 503),
                                ("/~app03/AssetBundles/v63000/AssetList_android.txt", 404),
                                ("/unknown", 404)):
                            self.assertEqual(response_status(path), expected)
                        break
                    except ConnectionRefusedError:
                        if time.monotonic() >= deadline:
                            self.fail("fresh service did not start listening")
                        time.sleep(0.05)
                self.assertTrue((runtime / f"resource-candidate-{port}.sqlite").is_file())
                self.assertFalse((runtime / "original-cipher.key").exists())
                self.assertFalse((runtime / "original-signature.key").exists())
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=5)
                process.stderr.close()

    def test_unified_entry_serves_news_resources_and_preserves_saves(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / "runtime"
            runtime.mkdir()
            assets = Path(directory) / "assets"
            (assets / "UI").mkdir(parents=True)
            (assets / "UI" / "sample.assetbundle").write_bytes(b"isolated resource")
            (runtime / "resource-root.txt").write_text(str(assets), encoding="utf-8")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith("PAZUANI_")}
            env.update(PAZUANI_SERVER_RUNTIME=str(runtime), PAZUANI_SERVER_PORT=str(port),
                       PYTHONDONTWRITEBYTECODE="1")
            server_dir = Path(__file__).resolve().parents[1]
            def start_server():
                process = subprocess.Popen(
                    [sys.executable, "-B", str(server_dir / "main.py")],
                    cwd=server_dir, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                deadline = time.monotonic() + 10
                while True:
                    if process.poll() is not None:
                        self.fail(f"server exited before listening: {process.stderr.read()!r}")
                    try:
                        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                        connection.request("GET", "/news")
                        response = connection.getresponse()
                        self.assertEqual(response.status, 200)
                        response.read()
                        connection.close()
                        return process
                    except ConnectionRefusedError:
                        if time.monotonic() >= deadline:
                            self.fail("service did not start listening")
                        time.sleep(0.05)

            def stop_server(process):
                process.terminate()
                process.wait(timeout=5)
                process.stderr.close()

            process = start_server()
            try:
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                connection.request("GET", "/news")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn("ローカル実装".encode(), response.read())
                connection.close()
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                connection.request("GET", "/~app03/AssetBundles/v63000/AssetList_android.txt")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn(b"UI/sample", response.read())
                connection.close()
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                connection.request("GET", "/~app03/v63000/request_app_version.php")
                response = connection.getresponse()
                self.assertEqual(response.status, 503)
                response.read()
                connection.close()
                self.assertTrue((runtime / f"resource-candidate-{port}.sqlite").is_file())

                db = runtime / f"resource-candidate-{port}.sqlite"
                with closing(sqlite3.connect(db)) as connection, connection:
                    connection.execute("INSERT INTO player_saves VALUES (?, ?)", ("signed-user", 42))
                stop_server(process)
                process = start_server()
                with closing(sqlite3.connect(db)) as connection:
                    self.assertEqual(connection.execute(
                        "SELECT character_id FROM player_saves WHERE user_id = ?", ("signed-user",)
                    ).fetchone(), (42,))
            finally:
                if process.poll() is None:
                    stop_server(process)


if __name__ == "__main__":
    unittest.main()
