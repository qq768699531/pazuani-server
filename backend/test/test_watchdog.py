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
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = temporary.name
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
                log_info.assert_called_once_with(
                    "设备转发: adb reverse tcp:53164 tcp:%d", 53184)

            self.assertEqual(observed["launcher"], (server_dir / "main.py").resolve())
            self.assertEqual(observed["port"], 53184)
            self.assertEqual(observed["stop_path"], private / "service-watcher.stop")
            self.assertIs(observed["log_stream"], sys.stdout)
            self.assertTrue((root / "runtime" / "resource-candidate-53184.log").is_file())

            self.assertTrue((private / "service-watcher.lock").is_file())
            self.assertFalse((private / "service-watcher.stop").exists())

    def test_real_backend_sources_are_watched(self):
        backend = watchdog_runner.SERVER_DIR
        snapshot = watchdog_runner.source_snapshot()
        for path in (backend / "database" / "statements.sql",
                     backend / "database" / "admin_statements.sql",
                     backend / "account" / "signed_character_routes.py",
                     watchdog_runner.ADMIN_DIR / "routes.py"):
            with self.subTest(path=path):
                self.assertIn(path, snapshot)
                reloader = watchdog_runner.ServiceReloader(Path("launcher.py"), 53184, io.StringIO())
                reloader.on_any_event(mock.Mock(is_directory=False, event_type="modified",
                                                src_path=str(path), dest_path=""))
                self.assertTrue(reloader.backend_changed)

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
        self.assertIs(start.call_args.kwargs["stdin"], subprocess.PIPE)
        self.assertEqual(start.call_args.kwargs["env"]["PAZUANI_WATCHDOG_PIPE"], "1")
        log.assert_not_called()

    def test_child_startup_failure_preserves_exit_code_without_logging_pid(self):
        child = mock.Mock(pid=10, returncode=7)
        child.poll.return_value = 7
        with (mock.patch.object(watchdog_runner, "port_is_free", return_value=True),
              mock.patch.object(watchdog_runner.subprocess, "Popen", return_value=child),
              mock.patch.object(watchdog_runner.time, "sleep"),
              mock.patch.object(watchdog_runner.logging, "info") as log):
            with self.assertRaisesRegex(RuntimeError, "服务启动失败，退出码 7"):
                watchdog_runner.start_service(Path("launcher.py"), watchdog_runner.PORT, io.StringIO())
        log.assert_not_called()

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

    def test_stop_waits_for_clean_exit_before_resorting_to_termination(self):
        child = mock.Mock()
        child.poll.return_value = None
        child.wait.return_value = 0
        watchdog_runner.stop_service(child)
        self.assertEqual(child.method_calls, [
            mock.call.poll(), mock.call.stdin.close(), mock.call.wait(timeout=15),
        ])
        child.reset_mock()
        child.wait.side_effect = [subprocess.TimeoutExpired("service", 15), -1]
        watchdog_runner.stop_service(child)
        self.assertEqual(child.method_calls, [
            mock.call.poll(), mock.call.stdin.close(), mock.call.wait(timeout=15),
            mock.call.terminate(), mock.call.wait(timeout=10),
        ])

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

    def _wait_for_lock(self, ready, first):
        deadline = time.monotonic() + 10
        while not ready.exists() and time.monotonic() < deadline:
            if first.poll() is not None:
                self.fail(f"监听器提前退出: {first.stderr.read()!r}")
            time.sleep(0.05)
        self.assertTrue(ready.exists())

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
            ready = stop.parent / "ready"
            env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
            first = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env)
            try:
                self._wait_for_lock(ready, first)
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

    def _stop_children(self, children):
        for child in children:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=10)

    def test_real_events_reload_code_and_news_and_stop(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = temporary.name
        root = Path(directory)
        source, news = root / "service", root / "news"
        source.mkdir()
        news.mkdir()
        launcher, page, main_file = source / "launcher.py", news / "index.html", root / "main.py"
        page.write_text("first", encoding="utf-8")
        main_file.write_text("print('main')\n", encoding="utf-8")
        launcher.write_text("import time\nprint('started', flush=True)\nimport sys; sys.stdin.buffer.read(1)\n", encoding="utf-8")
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
                launcher.write_text("import time\nprint('updated', flush=True)\nimport sys; sys.stdin.buffer.read(1)\n", encoding="utf-8")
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
                self._stop_children(children)
            self.assertFalse(thread.is_alive())
            self.assertFalse(errors)
            self.assertFalse(stop.exists())

    def _wait_for_reload(self, process, read_log, ready, count):
        deadline = time.monotonic() + 30
        while read_log().count(ready) < count and time.monotonic() < deadline:
            if process.poll() is not None:
                self.fail(f"重载时看门狗退出: {read_log()!r}")
            time.sleep(0.1)
        self.assertGreaterEqual(read_log().count(ready), count)

    def _stop_watcher(self, process, stop):
        if process.poll() is None:
            stop.touch()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)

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
            # Only the disposable deployment launches the isolated HTTP fixture.
            launcher = server_dir / "main.py"
            source = launcher.read_text(encoding="utf-8")
            launcher.write_text(source.replace('if __name__ == "__main__":\n    main()',
                                               'if __name__ == "__main__":\n    from test.isolated_server import run\n    run()'),
                                encoding="utf-8")
            runtime = root / "runtime"
            private = runtime / "private"
            assets = runtime / "resource"
            (private).mkdir(parents=True)
            (private / "enable-diagnostics").touch()
            diagnostics = private / "requests.jsonl"
            diagnostics.touch()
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
            # Keep the watcher writing while its parent waits for reloads.
            console = root / "console.log"
            with console.open("wb") as output:
                process = subprocess.Popen(command, cwd=root, env=env, stdout=output, stderr=subprocess.STDOUT)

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
                        self.fail(f"看门狗提前退出: {console.read_bytes()!r}; 日志：{read_log()}")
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
                ready = "服务器接入地址: http://127.0.0.1:53184"
                self.assertIn(ready, read_log())
                self.assertIn("管理后台: http://127.0.0.1:53184/admin/", read_log())
                self.assertIn("设备转发: adb reverse tcp:53164 tcp:53184", read_log())
                for unwanted in ("pid=", "旧 game.sqlite", "Using bundled", "Skill effects contain",
                                 "adb devices", "启动耗时", "Server listening"):
                    self.assertNotIn(unwanted, read_log())

                second = subprocess.run(command, cwd=server_dir, env=env, capture_output=True, timeout=10)
                self.assertNotEqual(second.returncode, 0)
                self.assertRegex(second.stderr.decode("utf-8", errors="replace"), r"(PermissionError|OSError)")
                self.assertEqual(request("/~app03/v63000/request_app_version.php")[0], 503)

                app_source = server_dir / "account" / "account_handler.py"
                with socket.create_connection(("127.0.0.1", port), timeout=10) as pending:
                    # Hold the last header until the old listener has stopped accepting.
                    pending.sendall(b"GET /news HTTP/1.0\r\nHost: 127.0.0.1:53184\r\nX-Request: drain-test\r\n")
                    app_source.write_text(
                        app_source.read_text(encoding="utf-8") + "\n# isolated reload verification\n",
                        encoding="utf-8",
                    )
                    deadline = time.monotonic() + 8
                    while "已停止接收新请求" not in read_log():
                        if time.monotonic() >= deadline:
                            self.fail(read_log())
                        time.sleep(0.05)
                    pending.sendall(b"\r\n")
                    with http.client.HTTPResponse(pending) as response:
                        response.begin()
                        self.assertEqual(response.status, 200)
                        self.assertIn("ローカル実装".encode(), response.read())
                self._wait_for_reload(process, read_log, ready, 2)
                self.assertEqual(diagnostics.read_text(encoding="utf-8").count("drain-test"), 1)

                page = server_dir / "news" / "index.html"
                page.write_text(
                    page.read_text(encoding="utf-8").replace("ローカル実装", "隔离更新"),
                    encoding="utf-8",
                )
                wait_for_news("隔离更新")
                self.assertGreaterEqual(read_log().count(ready), 3)
                self.assertEqual(request("/~app03/v63000/request_app_version.php")[0], 503)

                main_source = server_dir / "main.py"
                main_source.write_text(
                    main_source.read_text(encoding="utf-8") + "\n# isolated entry reload verification\n",
                    encoding="utf-8",
                )
                self._wait_for_reload(process, read_log, ready, 4)
                self.assertEqual(request("/~app03/v63000/request_app_version.php")[0], 503)

                stop.touch()
                process.wait(timeout=15)
                output = console.read_bytes()
                self.assertEqual(process.returncode, 0)
                self.assertIn(ready.encode(), output)
                self.assertIn("管理后台: http://127.0.0.1:53184/admin/".encode(), output)
                self.assertIn(b"HTTP time=", output)
                self.assertFalse(stop.exists())
                with socket.socket() as probe:
                    self.assertNotEqual(probe.connect_ex(("127.0.0.1", port)), 0)
                self.assertIn("按请求停止", read_log())
            finally:
                self._stop_watcher(process, stop)


class FrontendBackendWatchTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.backend = self.root / "backend"
        self.account = self.backend / "account"
        self.database = self.backend / "database"
        self.news = self.backend / "news"
        self.admin = self.backend / "admin"
        for directory in (self.account, self.database, self.news, self.admin, self.backend / "test"):
            directory.mkdir(parents=True)
        self.main = self.backend / "main.py"
        self.main.write_text("value = 1\n", encoding="utf-8")
        self.statements = self.database / "statements.sql"
        self.definition_statements = self.database / "definition_statements.sql"
        self.admin_statements = self.database / "admin_statements.sql"
        for path in (self.statements, self.definition_statements, self.admin_statements):
            path.write_text("-- sql\n", encoding="utf-8")
        (self.news / "index.html").write_text("<p>news</p>", encoding="utf-8")
        (self.admin / "routes.py").write_text("value = 1\n", encoding="utf-8")
        self.frontend = self.root / "frontend"
        (self.frontend / "src").mkdir(parents=True)
        (self.frontend / "public").mkdir()
        (self.frontend / "src" / "App.vue").write_text("<template/>\n", encoding="utf-8")
        (self.frontend / "index.html").write_text("<div id='app'></div>\n", encoding="utf-8")
        (self.frontend / "package.json").write_text('{"scripts": {"build": "vite build"}}\n', encoding="utf-8")
        (self.frontend / "vite.config.js").write_text("export default {};\n", encoding="utf-8")
        self.patches = [
            mock.patch.object(watchdog_runner, "SERVER_DIR", self.backend),
            mock.patch.object(watchdog_runner, "ADMIN_DIR", self.admin),
            mock.patch.object(watchdog_runner, "WATCH_DIRS", (self.account, self.database, self.news)),
            mock.patch.object(
                watchdog_runner,
                "WATCH_FILES",
                (self.main, self.statements, self.definition_statements, self.admin_statements),
            ),
            mock.patch.object(watchdog_runner, "FRONTEND_DIR", self.frontend),
        ]
        for patcher in self.patches:
            patcher.start()

    def tearDown(self):
        for patcher in reversed(self.patches):
            patcher.stop()
        self._temp.cleanup()

    def event(self, path, event_type="modified", dest_path=""):
        return mock.Mock(is_directory=False, event_type=event_type,
                         src_path=str(path), dest_path=str(dest_path))

    def reloader(self):
        reloader = watchdog_runner.ServiceReloader(Path("launcher.py"), 53184, io.StringIO())
        reloader.process = mock.Mock(pid=10, poll=lambda: None)
        return reloader

    def test_frontend_source_and_config_create_modify_delete_mark_pending_build(self):
        old_file = self.frontend / "src" / "Old.vue"
        old_file.write_text("<template>old</template>\n", encoding="utf-8")
        old_file.unlink()
        cases = [
            (self.frontend / "src" / "New.vue", "created"),
            (self.frontend / "package.json", "modified"),
            (self.frontend / "vite.config.js", "modified"),
            (self.frontend / "release.js", "created"),
            (self.frontend / "public" / "notice.txt", "created"),
            (old_file, "deleted"),
        ]
        for path, event_type in cases:
            with self.subTest(path=path.name, event_type=event_type):
                reloader = self.reloader()
                reloader.on_any_event(self.event(path, event_type))
                self.assertIsNotNone(reloader.changed_at)
                self.assertTrue(reloader.frontend_changed)
                self.assertFalse(reloader.backend_changed)

    def test_backend_source_and_config_create_modify_delete_mark_pending_restart(self):
        requirements = self.backend / "requirements.txt"
        requirements.write_text("watchdog==7.1.0\n", encoding="utf-8")
        old_page = self.news / "old.html"
        old_page.write_text("old", encoding="utf-8")
        old_page.unlink()
        cases = [
            (self.account / "new_module.py", "created"),
            (self.database / "queries.sql", "created"),
            (self.news / "extra.css", "modified"),
            (old_page, "deleted"),
            (requirements, "modified"),
            (self.admin / "routes.py", "modified"),
        ]
        for path, event_type in cases:
            with self.subTest(path=path.name, event_type=event_type):
                reloader = self.reloader()
                reloader.on_any_event(self.event(path, event_type))
                self.assertIsNotNone(reloader.changed_at)
                self.assertTrue(reloader.backend_changed)
                self.assertFalse(reloader.frontend_changed)

    def test_generated_cache_log_temp_test_and_watchdog_paths_are_ignored(self):
        ignored = [
            self.backend / "test" / "test_extra.py",
            self.account / "test_hidden.py",
            self.account / "__pycache__" / "module.cpython-312.pyc",
            self.admin / "dist" / "assets" / "app.js",
            self.admin / "assets" / "legacy.js",
            self.backend / "server_address.py",
            self.backend / "watchdog_runner.py",
            self.backend / "debug.log",
            self.account / "draft.tmp",
            self.account / ".DS_Store",
            self.backend / "SERVER.md",
            self.account / "module.py~",
            self.frontend / "node_modules" / "vue" / "index.js",
            self.frontend / "dist" / "assets" / "app.js",
            self.frontend / ".vite" / "deps" / "chunk.js",
            self.frontend / ".cache" / "entry",
            self.frontend / "test" / "autosave.test.js",
            self.frontend / "src" / "Component.test.js",
            self.frontend / "src" / "Component.spec.js",
            self.frontend / "logs" / "build.txt",
            self.frontend / "build.log",
            self.frontend / "vite.config.js.tmp",
            self.frontend / ".git" / "config",
            self.frontend / "src" / ".DS_Store",
            self.frontend / "src" / "watchdog_runner.py",
        ]
        for path in ignored:
            with self.subTest(path=str(path)):
                reloader = self.reloader()
                reloader.on_any_event(self.event(path, "modified"))
                self.assertIsNone(reloader.changed_at)
                self.assertFalse(reloader.backend_changed)
                self.assertFalse(reloader.frontend_changed)

    def test_backend_snapshot_covers_sources_config_and_excludes_generated_or_test_files(self):
        included = [
            self.backend / "requirements.txt",
            self.account / "new_module.py",
            self.account / "domain" / "rules.py",
            self.database / "queries.sql",
            self.news / "extra.css",
            self.admin / "sub" / "page.js",
        ]
        for path in included:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("value = 1\n" if path.suffix == ".py" else "data", encoding="utf-8")
        excluded = [
            self.backend / "test" / "test_extra.py",
            self.account / "test_hidden.py",
            self.account / "__pycache__" / "cached.py",
            self.admin / "dist" / "assets" / "app.js",
            self.admin / "assets" / "legacy.js",
            self.backend / "server_address.py",
            self.backend / "watchdog_runner.py",
            self.backend / "debug.log",
            self.account / "draft.tmp",
            self.backend / "SERVER.md",
        ]
        for path in excluded:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("ignored", encoding="utf-8")
        snapshot = watchdog_runner.source_snapshot()
        snapshot_paths = {path.resolve() for path in snapshot}
        for path in included:
            self.assertIn(path.resolve(), snapshot_paths)
        for path in excluded:
            self.assertNotIn(path.resolve(), snapshot_paths)
        watchdog_runner.validate_sources(snapshot)

    def test_watch_targets_cover_backend_and_frontend_without_nested_duplicates(self):
        targets = dict(watchdog_runner.watch_targets())
        self.assertTrue(targets[self.backend.resolve()])
        self.assertTrue(targets[self.frontend.resolve()])
        self.assertNotIn(self.account.resolve(), targets)

    def test_build_frontend_runs_npm_in_frontend_cwd_without_custom_environment(self):
        completed = mock.Mock(returncode=0, stdout="vite built\n", stderr="")
        with mock.patch.object(watchdog_runner.subprocess, "run", return_value=completed) as run:
            output = watchdog_runner.build_frontend()
        self.assertEqual(output, "vite built\n")
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["npm", "run", "build"])
        self.assertEqual(Path(kwargs["cwd"]).resolve(), self.frontend.resolve())
        self.assertEqual(kwargs["shell"], os.name == "nt")
        self.assertEqual(kwargs["stderr"], subprocess.STDOUT)
        self.assertIs(kwargs["stdin"], subprocess.DEVNULL)
        self.assertNotIn("env", kwargs)

    def test_build_frontend_failure_preserves_original_output_and_exit_code(self):
        completed = mock.Mock(returncode=2, stdout="vite v7\n", stderr="ERROR: failed to resolve ./src/App.vue\n")
        with mock.patch.object(watchdog_runner.subprocess, "run", return_value=completed):
            with self.assertRaises(watchdog_runner.FrontendBuildError) as raised:
                watchdog_runner.build_frontend()
        self.assertEqual(raised.exception.returncode, 2)
        self.assertIn("vite v7", raised.exception.output)
        self.assertIn("ERROR: failed to resolve ./src/App.vue", str(raised.exception))
        with mock.patch.object(watchdog_runner.subprocess, "run", side_effect=OSError("npm missing")):
            with self.assertRaisesRegex(watchdog_runner.FrontendBuildError, "npm missing"):
                watchdog_runner.build_frontend()

    def test_debounce_merges_frontend_and_backend_changes_into_one_build_and_restart(self):
        reloader = self.reloader()
        old_process = reloader.process
        new_process = mock.Mock(pid=11, poll=lambda: None)
        snapshot = {self.main: b"value = 1\n"}
        with (mock.patch.object(watchdog_runner, "STABLE_SECONDS", 2),
              mock.patch.object(watchdog_runner.time, "monotonic", side_effect=[100, 101, 102, 103, 105]),
              mock.patch.object(watchdog_runner, "source_snapshot", return_value=snapshot) as source,
              mock.patch.object(watchdog_runner, "validate_sources") as validate,
              mock.patch.object(watchdog_runner, "build_frontend", return_value="built") as build,
              mock.patch.object(watchdog_runner, "stop_service") as stop,
              mock.patch.object(watchdog_runner, "start_service", return_value=new_process) as start):
            reloader.on_any_event(self.event(self.frontend / "src" / "App.vue"))
            reloader.on_any_event(self.event(self.frontend / "package.json"))
            reloader.on_any_event(self.event(self.main))
            self.assertIsNone(reloader.reload_if_due())
            build.assert_not_called()
            stop.assert_not_called()
            start.assert_not_called()
            self.assertTrue(reloader.reload_if_due())
        source.assert_called_once_with()
        validate.assert_called_once_with(snapshot)
        build.assert_called_once_with()
        stop.assert_called_once_with(old_process)
        start.assert_called_once_with(reloader.launcher, reloader.port, reloader.log_stream)
        self.assertIs(reloader.process, new_process)
        self.assertIsNone(reloader.changed_at)
        self.assertFalse(reloader.backend_changed)
        self.assertFalse(reloader.frontend_changed)

    def test_debounce_restarts_window_while_changes_continue(self):
        reloader = self.reloader()
        new_process = mock.Mock(pid=11, poll=lambda: None)
        with (mock.patch.object(watchdog_runner, "STABLE_SECONDS", 2),
              mock.patch.object(watchdog_runner.time, "monotonic", side_effect=[10, 11, 12, 13, 14]),
              mock.patch.object(watchdog_runner, "build_frontend", return_value="built") as build,
              mock.patch.object(watchdog_runner, "stop_service"),
              mock.patch.object(watchdog_runner, "start_service", return_value=new_process)):
            reloader.on_any_event(self.event(self.frontend / "src" / "App.vue"))
            reloader.on_any_event(self.event(self.frontend / "src" / "App.vue"))
            reloader.on_any_event(self.event(self.frontend / "vite.config.js"))
            self.assertIsNone(reloader.reload_if_due())
            build.assert_not_called()
            self.assertTrue(reloader.reload_if_due())
        build.assert_called_once_with()

    def test_frontend_build_failure_logs_original_error_keeps_old_service_and_recovers(self):
        reloader = self.reloader()
        old_process = reloader.process
        new_process = mock.Mock(pid=11, poll=lambda: None)
        failed = mock.Mock(returncode=1, stdout="vite: ERROR in src/App.vue\n", stderr="")
        succeeded = mock.Mock(returncode=0, stdout="built\n", stderr="")
        with (mock.patch.object(watchdog_runner, "STABLE_SECONDS", 0),
              mock.patch.object(watchdog_runner.subprocess, "run", side_effect=[failed, succeeded]) as run,
              mock.patch.object(watchdog_runner, "stop_service") as stop,
              mock.patch.object(watchdog_runner, "start_service", return_value=new_process) as start):
            reloader.on_any_event(self.event(self.frontend / "src" / "App.vue"))
            with self.assertLogs(level="ERROR") as logs:
                self.assertFalse(reloader.reload_if_due())
            self.assertIn("vite: ERROR in src/App.vue", "\n".join(logs.output))
            self.assertIn("前端构建失败", "\n".join(logs.output))
            stop.assert_not_called()
            start.assert_not_called()
            self.assertIs(reloader.process, old_process)
            self.assertIsNone(reloader.changed_at)
            self.assertFalse(reloader.frontend_changed)
            self.assertIsNone(reloader.reload_if_due())
            self.assertEqual(run.call_count, 1)
            (self.frontend / "src" / "App.vue").write_text("<template>fixed</template>\n", encoding="utf-8")
            reloader.on_any_event(self.event(self.frontend / "src" / "App.vue"))
            self.assertTrue(reloader.reload_if_due())
            self.assertEqual(run.call_count, 2)
        stop.assert_called_once_with(old_process)
        start.assert_called_once_with(reloader.launcher, reloader.port, reloader.log_stream)
        self.assertIs(reloader.process, new_process)

    def test_frontend_change_during_build_triggers_rebuild_of_latest_source(self):
        reloader = self.reloader()
        old_process = reloader.process
        first_process = mock.Mock(pid=11, poll=lambda: None)
        second_process = mock.Mock(pid=12, poll=lambda: None)
        builds = []

        def fake_build():
            content = (self.frontend / "src" / "App.vue").read_text(encoding="utf-8")
            builds.append(content)
            if len(builds) == 1:
                (self.frontend / "src" / "App.vue").write_text("<template>latest</template>\n", encoding="utf-8")
                reloader.on_any_event(self.event(self.frontend / "src" / "App.vue"))
            return "built"

        with (mock.patch.object(watchdog_runner, "STABLE_SECONDS", 0),
              mock.patch.object(watchdog_runner, "build_frontend", side_effect=fake_build),
              mock.patch.object(watchdog_runner, "stop_service") as stop,
              mock.patch.object(watchdog_runner, "start_service", side_effect=[first_process, second_process]) as start):
            reloader.on_any_event(self.event(self.frontend / "src" / "App.vue"))
            self.assertTrue(reloader.reload_if_due())
            self.assertEqual(builds, ["<template/>\n"])
            self.assertTrue(reloader.frontend_changed)
            self.assertIsNotNone(reloader.changed_at)
            self.assertTrue(reloader.reload_if_due())
            self.assertEqual(builds, ["<template/>\n", "<template>latest</template>\n"])
            self.assertIsNone(reloader.reload_if_due())
        self.assertEqual(builds, ["<template/>\n", "<template>latest</template>\n"])
        self.assertEqual(start.call_count, 2)
        self.assertEqual(stop.call_count, 2)
        self.assertIs(reloader.process, second_process)

    def _wait_for_watch(self, ready, errors):
        deadline = time.monotonic() + 10
        while not ready() and time.monotonic() < deadline:
            if errors:
                raise errors[0]
            time.sleep(0.02)

    def test_real_watch_rebuilds_when_frontend_changes_during_build_and_stops_cleanly(self):
        stop_path = self.root / "stop-marker"
        log_path = self.root / "watch.log"
        build_started = threading.Event()
        release_build = threading.Event()
        builds = []
        processes = []
        stopped = []
        errors = []

        def fake_run(command, **kwargs):
            content = (self.frontend / "src" / "App.vue").read_text(encoding="utf-8")
            builds.append((list(command), kwargs.get("cwd"), content))
            if len(builds) == 1:
                build_started.set()
                if not release_build.wait(timeout=10):
                    raise RuntimeError("mock build did not resume")
            return mock.Mock(returncode=0, stdout="built\n", stderr="")

        def fake_start(*args, **kwargs):
            process = mock.Mock(pid=100 + len(processes))
            process.poll.return_value = None
            process.exit_code = None
            processes.append(process)
            return process

        def fake_stop(process):
            process.poll.return_value = 0
            stopped.append(process)

        def run_watch(log):
            try:
                watchdog_runner.watch(self.main, 53184, stop_path, log)
            except BaseException as error:
                errors.append(error)

        with (log_path.open("a", encoding="utf-8", buffering=1) as log,
              mock.patch.object(watchdog_runner, "POLL_SECONDS", 0.02),
              mock.patch.object(watchdog_runner, "STABLE_SECONDS", 0.1),
              mock.patch.object(watchdog_runner, "start_service", side_effect=fake_start),
              mock.patch.object(watchdog_runner, "stop_service", side_effect=fake_stop),
              mock.patch.object(watchdog_runner.subprocess, "run", side_effect=fake_run)):
            thread = threading.Thread(target=run_watch, args=(log,))
            thread.start()
            try:
                self._wait_for_watch(lambda: len(processes) >= 1, errors)
                self.assertEqual(len(processes), 1)
                (self.frontend / "src" / "App.vue").write_text("<template>first</template>\n", encoding="utf-8")
                self.assertTrue(build_started.wait(timeout=10), "前端构建未开始")
                (self.frontend / "src" / "App.vue").write_text("<template>final</template>\n", encoding="utf-8")
                time.sleep(0.25)
                release_build.set()
                self._wait_for_watch(lambda: len(builds) >= 2 and len(processes) >= 3, errors)
                self.assertGreaterEqual(len(builds), 2)
                self.assertGreaterEqual(len(processes), 3)
                self.assertEqual(builds[0][2], "<template>first</template>\n")
                self.assertEqual(builds[-1][2], "<template>final</template>\n")
                self.assertEqual(builds[-1][0], ["npm", "run", "build"])
                self.assertEqual(Path(builds[-1][1]).resolve(), self.frontend.resolve())
                stop_path.touch()
                thread.join(timeout=10)
            finally:
                release_build.set()
                if thread.is_alive():
                    stop_path.touch()
                    thread.join(timeout=10)
                if thread.is_alive():
                    self.fail("看门狗未停止")
        self.assertFalse(errors)
        self.assertFalse(stop_path.exists())
        self.assertTrue(stopped)
        self.assertEqual(processes[-1].poll(), 0)

    def test_keyboard_interrupt_and_exit_clean_up_observer_and_service(self):
        child = mock.Mock(pid=10, poll=lambda: None)
        observer = mock.Mock()
        stop_path = self.root / "stop-marker"
        with (mock.patch.object(watchdog_runner, "source_snapshot", return_value={self.main: b"value = 1\n"}),
              mock.patch.object(watchdog_runner, "Observer", return_value=observer),
              mock.patch.object(watchdog_runner, "watch_targets", return_value=[(self.backend, True)]),
              mock.patch.object(watchdog_runner, "start_service", return_value=child),
              mock.patch.object(watchdog_runner, "stop_service") as stop,
              mock.patch.object(watchdog_runner.time, "sleep", side_effect=KeyboardInterrupt)):
            with self.assertRaises(KeyboardInterrupt):
                watchdog_runner.watch(self.main, 53184, stop_path, io.StringIO())
        observer.stop.assert_called_once_with()
        observer.join.assert_called_once_with()
        stop.assert_called_once_with(child)


if __name__ == "__main__":
    unittest.main()
