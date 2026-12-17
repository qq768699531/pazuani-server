import http.client
import io
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import watchdog_runner as watchdog_runner
import server_address


class WatchServiceTests(unittest.TestCase):
    def test_main_rejects_external_startup_arguments(self):
        with mock.patch.object(watchdog_runner.sys, "argv",
                               ["watchdog_runner.py", "--port", "53185"]):
            with self.assertRaisesRegex(SystemExit, "accepts no command-line arguments"):
                watchdog_runner.main()

    def test_admin_urls_use_only_loopback_and_explicit_valid_lan_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            config = runtime / "admin-lan-host.txt"
            with mock.patch.object(socket, "socket", side_effect=AssertionError("no sockets")):
                self.assertEqual(server_address.admin_urls(runtime),
                                 ("http://127.0.0.1:53184/admin/",))
                config.write_text("192.168.10.8\n", encoding="utf-8")
                self.assertEqual(server_address.configured_lan_host(runtime), "192.168.10.8")
                self.assertEqual(server_address.admin_urls(runtime), (
                    "http://127.0.0.1:53184/admin/", "http://192.168.10.8:53184/admin/"))
                for invalid in ("0.0.0.0", "127.0.0.1", "8.8.8.8", "", "192.168.1.2:53184"):
                    config.write_text(invalid, encoding="utf-8")
                    with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "private IPv4"):
                        server_address.admin_urls(runtime)

    @unittest.skipUnless(os.name == "nt", "需要 Windows 文件锁")
    def test_main_uses_root_derived_defaults_and_runtime_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            server_dir = root / "backend"
            server_dir.mkdir()
            (server_dir / "main.py").touch()
            private = root / "runtime" / "private"
            private.mkdir(parents=True)
            (private.parent / "admin-lan-host.txt").write_text("192.168.10.8", encoding="utf-8")
            observed = {}

            def stop_watch(launcher, port, stop_path, log_stream):
                observed.update({
                    "launcher": launcher,
                    "port": port,
                    "stop_path": stop_path,
                    "log_stream": log_stream,
                })
                stop_path.touch()
                stop_path.unlink()

            with (mock.patch.object(watchdog_runner, "SERVER_DIR", server_dir),
                  mock.patch.object(watchdog_runner, "acquire_singleton"),
                  mock.patch.object(watchdog_runner, "keep_children_in_job"),
                  mock.patch.object(watchdog_runner, "watch", side_effect=stop_watch),
                  mock.patch.object(watchdog_runner.logging, "info") as log_info,
                  mock.patch.object(watchdog_runner.logging, "getLogger"),
                  mock.patch.object(watchdog_runner.logging, "basicConfig"),
                  mock.patch.object(socket, "socket", side_effect=AssertionError("no sockets")),
                  mock.patch.object(watchdog_runner.sys, "argv", ["watchdog_runner.py"])):
                watchdog_runner.main()
                log_info.assert_any_call(
                    "先启动模拟器并确认 adb devices 中设备状态为 device，再执行：adb -s <设备序列号> reverse tcp:53164 tcp:%d",
                    53184,
                )
                for host in ("127.0.0.1", "192.168.10.8"):
                    log_info.assert_any_call(
                        "管理后台地址（监听就绪后可访问，以 Server listening on 为准）：%s",
                        f"http://{host}:53184/admin/",
                    )

            self.assertEqual(observed["launcher"], (server_dir / "main.py").resolve())
            self.assertEqual(observed["port"], 53184)
            self.assertEqual(observed["stop_path"], private / "service-watcher.stop")
            self.assertIs(observed["log_stream"], sys.stdout)
            self.assertTrue((root / "runtime" / "resource-candidate-53184.log").is_file())

            self.assertTrue((private / "service-watcher.lock").is_file())
            self.assertFalse((private / "service-watcher.stop").exists())

    def test_database_statement_changes_trigger_reload(self):
        statement_file = watchdog_runner.SERVER_DIR / "database" / "statements.sql"
        self.assertIn(statement_file, watchdog_runner.source_snapshot())
        reloader = watchdog_runner.ServiceReloader(Path("launcher.py"), 53184, io.StringIO())
        event = mock.Mock(is_directory=False, event_type="modified",
                          src_path=str(statement_file), dest_path="")
        reloader.on_any_event(event)
        self.assertIsNotNone(reloader.changed_at)

    def test_account_route_changes_trigger_reload(self):
        source = watchdog_runner.SERVER_DIR / "account" / "signed_character_routes.py"
        self.assertIn(source, watchdog_runner.source_snapshot())
        reloader = watchdog_runner.ServiceReloader(Path("launcher.py"), 53184, io.StringIO())
        reloader.on_any_event(mock.Mock(is_directory=False, event_type="modified",
                                        src_path=str(source), dest_path=""))
        self.assertIsNotNone(reloader.changed_at)

    def test_port_probe_uses_configured_server_host(self):
        connection = mock.MagicMock()
        connection.__enter__.return_value = connection
        connection.connect_ex.return_value = 10061
        with mock.patch.object(watchdog_runner.socket, "socket", return_value=connection):
            self.assertTrue(watchdog_runner.port_is_free(watchdog_runner.PORT))
        connection.connect_ex.assert_called_once_with(
            (watchdog_runner.SERVER_HOST, watchdog_runner.PORT)
        )

    def test_child_uses_the_unified_entry(self):
        child = mock.Mock(pid=10)
        child.poll.return_value = None
        with (mock.patch.object(watchdog_runner, "port_is_free", return_value=True),
              mock.patch.object(watchdog_runner.subprocess, "Popen", return_value=child) as start,
              mock.patch.object(watchdog_runner.time, "sleep"),
              mock.patch.object(watchdog_runner.logging, "info") as log):
            watchdog_runner.start_service(Path("launcher.py"), watchdog_runner.PORT, io.StringIO())
        self.assertEqual(start.call_args.args[0],
                         [sys.executable, "-B", "-u", str(Path("launcher.py"))])
        self.assertNotIn("env", start.call_args.kwargs)
        log.assert_called_once_with(
            "自动监听：服务进程已创建且仍存活 pid=%d；监听就绪以 Server listening on 为准", 10)

    def test_child_rejects_port_different_from_unified_entry(self):
        with mock.patch.object(watchdog_runner.subprocess, "Popen") as start:
            with self.assertRaisesRegex(ValueError, "统一监听地址"):
                watchdog_runner.start_service(Path("launcher.py"), watchdog_runner.PORT + 1, io.StringIO())
        start.assert_not_called()

    def test_move_into_watched_file_is_debounced(self):
        source = watchdog_runner.SERVER_DIR / "main.py"
        reloader = watchdog_runner.ServiceReloader(source, 53184, io.StringIO())
        event = mock.Mock(is_directory=False, event_type="moved",
                          src_path=str(source.with_suffix(".tmp")), dest_path=str(source))
        with mock.patch.object(watchdog_runner.time, "monotonic", side_effect=[10, 11]):
            reloader.on_any_event(event)
            reloader.reload_if_due()
        self.assertEqual(reloader.changed_at, 10)

    def test_existing_named_mutex_rejects_second_watcher(self):
        kernel = mock.Mock()
        kernel.CreateMutexW.return_value = 123
        with (mock.patch.object(watchdog_runner.ctypes, "WinDLL", return_value=kernel),
              mock.patch.object(watchdog_runner.ctypes, "set_last_error"),
              mock.patch.object(watchdog_runner.ctypes, "get_last_error", return_value=183)):
            with self.assertRaisesRegex(RuntimeError, "已运行"):
                watchdog_runner.acquire_singleton()
        kernel.CloseHandle.assert_called_once_with(123)

    def test_conflicting_port_never_starts_child(self):
        with (mock.patch.object(watchdog_runner, "port_is_free", return_value=False),
              mock.patch.object(watchdog_runner.subprocess, "Popen") as start):
            with self.assertRaisesRegex(RuntimeError, "已被占用"):
                watchdog_runner.start_service(Path("launcher.py"), 53184, io.StringIO())
        start.assert_not_called()

    def test_failed_stop_keeps_marker_and_does_not_retry(self):
        child = mock.Mock(pid=10)
        child.poll.return_value = None
        stop = mock.Mock()
        stop.exists.return_value = True
        observer = mock.Mock()
        with (mock.patch.object(watchdog_runner, "source_snapshot", return_value={Path("a.py"): b"x = 1"}),
              mock.patch.object(watchdog_runner, "Observer", return_value=observer),
              mock.patch.object(watchdog_runner, "start_service", return_value=child),
              mock.patch.object(watchdog_runner, "stop_service", side_effect=RuntimeError("停止失败")) as stopping,
              mock.patch.object(watchdog_runner, "POLL_SECONDS", 0.001)):
            with self.assertRaisesRegex(RuntimeError, "停止失败"):
                watchdog_runner.watch(Path("launcher.py"), 53184, stop, io.StringIO())
        stop.unlink.assert_not_called()
        stopping.assert_called_once_with(child)

    def test_invalid_reload_propagates_syntax_error_without_restarting(self):
        child = mock.Mock(pid=10)
        child.poll.return_value = None
        reloader = watchdog_runner.ServiceReloader(Path("launcher.py"), 53184, io.StringIO())
        reloader.process = child
        source = Path("account_handler.py")
        with (mock.patch.object(watchdog_runner, "source_snapshot",
                                return_value={source: b"value ="}),
              mock.patch.object(watchdog_runner, "STABLE_SECONDS", 0),
              mock.patch.object(watchdog_runner, "stop_service") as stop,
              mock.patch.object(watchdog_runner, "start_service") as start):
            reloader.changed_at = 0
            with self.assertRaises(SyntaxError):
                reloader.reload_if_due()
            stop.assert_not_called()
            start.assert_not_called()
        self.assertIs(reloader.process, child)

    def test_stop_timeout_propagates_original_error(self):
        child = mock.Mock(pid=10)
        child.poll.return_value = None
        error = subprocess.TimeoutExpired("service", 10)
        child.wait.side_effect = error
        with self.assertRaises(subprocess.TimeoutExpired) as raised:
            watchdog_runner.stop_service(child)
        self.assertIs(raised.exception, error)

    def test_failed_reload_stop_never_starts_another_process(self):
        child = mock.Mock(pid=10)
        child.poll.return_value = None
        reloader = watchdog_runner.ServiceReloader(Path("launcher.py"), 53184, io.StringIO())
        reloader.process = child
        with (mock.patch.object(watchdog_runner, "source_snapshot", return_value={Path("a.py"): b"x = 1"}),
              mock.patch.object(watchdog_runner, "STABLE_SECONDS", 0),
              mock.patch.object(watchdog_runner, "stop_service", side_effect=RuntimeError("停止失败")) as stop,
              mock.patch.object(watchdog_runner, "start_service") as start):
            reloader.changed_at = 0
            with self.assertRaisesRegex(RuntimeError, "停止失败"):
                reloader.reload_if_due()
        stop.assert_called_once_with(child)
        start.assert_not_called()
        self.assertIsNone(reloader.process)

    def test_child_crash_exits_without_restarting(self):
        child = mock.Mock(pid=10, returncode=3)
        child.poll.return_value = 3
        stop = mock.Mock()
        stop.exists.return_value = False
        with (mock.patch.object(watchdog_runner, "source_snapshot", return_value={Path("a.py"): b"x = 1"}),
              mock.patch.object(watchdog_runner, "Observer"),
              mock.patch.object(watchdog_runner, "start_service", return_value=child) as start,
              mock.patch.object(watchdog_runner, "POLL_SECONDS", 0.001)):
            with self.assertRaisesRegex(RuntimeError, "不自动重试"):
                watchdog_runner.watch(Path("launcher.py"), 53184, stop, io.StringIO())
        start.assert_called_once()

    def test_isolated_watchers_contend_for_control_lock(self):
        if os.name != "nt":
            self.skipTest("需要 Windows 文件锁")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            server_dir = root / "backend"
            server_dir.mkdir()
            (server_dir / "main.py").touch()
            script = """
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[2])
import watchdog_runner as watcher
watcher.SERVER_DIR = Path(sys.argv[1]) / 'backend'
watcher.acquire_singleton = lambda: None
watcher.keep_children_in_job = lambda: None
def watch(launcher, port, stop, log):
    (stop.parent / 'ready').touch()
    while not stop.exists():
        time.sleep(0.05)
    stop.unlink()
watcher.watch = watch
sys.argv = ['watchdog_runner']
watcher.main()
"""
            command = [
                sys.executable, "-c", script, str(root),
                str(Path(__file__).resolve().parents[2]),
            ]
            stop = root / "runtime" / "private" / "service-watcher.stop"
            env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
            first = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env)
            try:
                deadline = time.monotonic() + 10
                while not (root / "ready").exists() and time.monotonic() < deadline:
                    if first.poll() is not None:
                        self.fail(f"监听器提前退出: {first.stderr.read()!r}")
                    time.sleep(0.05)
                self.assertTrue((root / "ready").exists())
                second = subprocess.run(command, capture_output=True, timeout=10, env=env)
                self.assertNotEqual(second.returncode, 0)
                self.assertRegex(second.stderr.decode("utf-8"), r"(PermissionError|OSError)")
                self.assertIsNone(first.poll())
            finally:
                stop.touch()
                try:
                    first.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    first.kill()
                    first.communicate()
                    self.fail("隔离监听器未停止")
            self.assertEqual(first.returncode, 0)

    def test_real_events_reload_code_and_news_and_stop(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, news = root / "service", root / "news"
            source.mkdir()
            news.mkdir()
            launcher, page, main_file = source / "launcher.py", news / "index.html", root / "main.py"
            page.write_text("first", encoding="utf-8")
            main_file.write_text("print('main')\n", encoding="utf-8")
            launcher.write_text("import time\nprint('started', flush=True)\ntime.sleep(60)\n", encoding="utf-8")
            log_path, stop = root / "watch.log", root / "stop"
            children, errors = [], []
            real_popen = subprocess.Popen

            def start_child(*args, **kwargs):
                child = real_popen(*args, **kwargs)
                children.append(child)
                return child

            def run_watch(log):
                try:
                    watchdog_runner.watch(launcher, 53184, stop, log)
                except Exception as error:
                    errors.append(error)

            def wait_for_count(count):
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    if len(children) >= count and "started" in log_path.read_text(encoding="utf-8"):
                        return
                    if errors:
                        raise errors[0]
                    time.sleep(0.05)
                self.fail(f"未观察到第 {count} 个进程")

            with (log_path.open("a", encoding="utf-8", buffering=1) as log,
                  mock.patch.object(watchdog_runner, "WATCH_DIRS", (source, news)),
                  mock.patch.object(watchdog_runner, "WATCH_FILES", (main_file,)),
                  mock.patch.object(watchdog_runner, "POLL_SECONDS", 0.05),
                  mock.patch.object(watchdog_runner, "STABLE_SECONDS", 0.2),
                  mock.patch.object(watchdog_runner, "port_is_free", return_value=True),
                  mock.patch.object(watchdog_runner.subprocess, "Popen", side_effect=start_child)):
                thread = threading.Thread(target=run_watch, args=(log,))
                thread.start()
                try:
                    wait_for_count(1)
                    page.write_text("second", encoding="utf-8")
                    wait_for_count(2)
                    self.assertIsNotNone(children[0].poll())
                    deadline = time.monotonic() + 10
                    while log_path.read_text(encoding="utf-8").count("started") < 2 and time.monotonic() < deadline:
                        time.sleep(0.05)
                    self.assertGreaterEqual(log_path.read_text(encoding="utf-8").count("started"), 2)
                    launcher.write_text("import time\nprint('updated', flush=True)\ntime.sleep(60)\n", encoding="utf-8")
                    wait_for_count(3)
                    self.assertIsNotNone(children[1].poll())
                    deadline = time.monotonic() + 10
                    while "updated" not in log_path.read_text(encoding="utf-8") and time.monotonic() < deadline:
                        time.sleep(0.05)
                    contents = log_path.read_text(encoding="utf-8")
                    self.assertGreaterEqual(contents.count("started"), 2)
                    self.assertIn("updated", contents)
                    main_file.write_text("print('updated main')\n", encoding="utf-8")
                    wait_for_count(4)
                    self.assertIsNotNone(children[2].poll())
                    self.assertIsNone(children[3].poll())
                finally:
                    stop.touch()
                    thread.join(timeout=10)
                    for child in children:
                        if child.poll() is None:
                            child.kill()
                            child.wait(timeout=10)
                self.assertFalse(thread.is_alive())
                self.assertFalse(errors)
                self.assertFalse(stop.exists())

    @unittest.skipUnless(os.name == "nt", "真实部署看门狗只支持 Windows")
    def test_isolated_deployment_runs_one_server_reloads_and_stops(self):
        port = watchdog_runner.PORT
        try:
            with socket.socket() as reservation:
                reservation.bind(("127.0.0.1", port))
        except OSError:
            self.skipTest(f"默认端口 {port} 已占用；不停止现有服务")
        source_server = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            server_dir = root / "backend"
            shutil.copytree(
                source_server,
                server_dir,
                ignore=shutil.ignore_patterns("test_*.py", "__pycache__", ".gitignore", ".gdignore"),
            )
            runtime = root / "runtime"
            private = runtime / "private"
            assets = runtime / "resource"
            (private).mkdir(parents=True)
            (assets / "UI").mkdir(parents=True)
            (assets / "UI" / "sample.assetbundle").write_bytes(b"isolated test resource")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            log = runtime / f"resource-candidate-{port}.log"
            log.touch()
            stop = private / "service-watcher.stop"
            watcher = root / "watchdog_runner.py"
            shutil.copy2(source_server.parent / watcher.name, watcher)
            env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
            command = [sys.executable, "-B", str(watcher)]
            process = subprocess.Popen(
                command,
                cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )

            def read_log():
                return log.read_text(encoding="utf-8", errors="replace")

            def request(path):
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                try:
                    connection.request("GET", path)
                    response = connection.getresponse()
                    return response.status, response.read()
                finally:
                    connection.close()

            def wait_for_news(text, timeout=30):
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail(f"看门狗提前退出: {process.stdout.read()!r}; 日志：{read_log()}")
                    try:
                        status, body = request("/news")
                        if status == 200 and text.encode() in body:
                            return
                    except (ConnectionRefusedError, TimeoutError, OSError):
                        pass
                    time.sleep(0.1)
                self.fail(f"新闻路由未提供预期内容：{text}; 日志：{read_log()}")

            try:
                wait_for_news("ローカル実装")
                status, _ = request("/~app03/v63000/request_app_version.php")
                self.assertEqual(status, 503)
                status, body = request("/~app03/AssetBundles/v63000/AssetList_android.txt")
                self.assertEqual(status, 200)
                self.assertIn(b"UI/sample", body)
                self.assertIn("Server listening", read_log())

                second = subprocess.run(command, cwd=server_dir, env=env, capture_output=True, timeout=10)
                self.assertNotEqual(second.returncode, 0)
                self.assertRegex(second.stderr.decode("utf-8", errors="replace"), r"(PermissionError|OSError)")
                self.assertEqual(request("/~app03/v63000/request_app_version.php")[0], 503)

                app_source = server_dir / "account" / "account_handler.py"
                app_source.write_text(
                    app_source.read_text(encoding="utf-8") + "\n# isolated reload verification\n",
                    encoding="utf-8",
                )
                deadline = time.monotonic() + 30
                while read_log().count("Server listening") < 2 and time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail(f"服务代码重载时看门狗退出: {process.stdout.read()!r}")
                    time.sleep(0.1)
                self.assertGreaterEqual(read_log().count("Server listening"), 2)

                page = server_dir / "news" / "index.html"
                page.write_text(
                    page.read_text(encoding="utf-8").replace("ローカル実装", "隔离更新"),
                    encoding="utf-8",
                )
                wait_for_news("隔离更新")
                self.assertGreaterEqual(read_log().count("Server listening"), 3)
                self.assertEqual(request("/~app03/v63000/request_app_version.php")[0], 503)

                main_source = server_dir / "main.py"
                main_source.write_text(
                    main_source.read_text(encoding="utf-8") + "\n# isolated entry reload verification\n",
                    encoding="utf-8",
                )
                deadline = time.monotonic() + 30
                while read_log().count("Server listening") < 4 and time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail(f"统一入口重载时看门狗退出: {process.stdout.read()!r}")
                    time.sleep(0.1)
                self.assertGreaterEqual(read_log().count("Server listening"), 4)
                self.assertEqual(request("/~app03/v63000/request_app_version.php")[0], 503)

                stop.touch()
                output, _ = process.communicate(timeout=15)
                self.assertEqual(process.returncode, 0)
                self.assertIn(b"Server listening", output)
                self.assertIn(b"HTTP time=", output)
                self.assertFalse(stop.exists())
                with socket.socket() as probe:
                    self.assertNotEqual(probe.connect_ex(("127.0.0.1", port)), 0)
                self.assertIn("按请求停止", read_log())
            finally:
                if process.poll() is None:
                    stop.touch()
                    try:
                        process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=10)
                if process.stdout:
                    process.stdout.close()


if __name__ == "__main__":
    unittest.main()
