import tempfile
import unittest
from pathlib import Path
from unittest import mock

from admin import frontend_build
import watchdog_runner


class FrontendBuildTests(unittest.TestCase):
    def test_release_is_reused_offline_and_stale_sources_fail_without_running_tools(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            frontend, dist = root / "frontend", root / "dist"
            frontend.mkdir()
            for name in ("package.json", "package-lock.json", "vite.config.js", "index.html"):
                (frontend / name).write_text(name, encoding="utf-8")
            source = frontend / "src"
            source.mkdir()
            (source / "App.vue").write_bytes(b"first\nsecond\n")
            (dist / "assets").mkdir(parents=True)
            (dist / "index.html").write_text('<script src="/admin/assets/index-ab12.js"></script>', encoding="utf-8")
            (dist / "assets" / "index-ab12.js").write_text("ok", encoding="utf-8")
            with (mock.patch.object(frontend_build, "_FRONTEND", frontend),
                  mock.patch.object(frontend_build, "_DIST", dist),
                  mock.patch("subprocess.run", side_effect=AssertionError("runtime build prohibited")),
                  mock.patch("shutil.which", side_effect=AssertionError("runtime Node lookup prohibited"))):
                frontend_build.stamp_release()
                frontend_build.ensure_frontend()
                frontend_build.ensure_frontend()
                (source / "App.vue").write_bytes(b"first\r\nsecond\r\n")
                frontend_build.ensure_frontend()
                (frontend / "index.html").write_text("changed", encoding="utf-8")
                with self.assertRaisesRegex(RuntimeError, "npm run build"):
                    frontend_build.ensure_frontend()

    def test_missing_assets_report_failure_without_installing_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            with (mock.patch.object(frontend_build, "_DIST", Path(directory)),
                  mock.patch("subprocess.run", side_effect=AssertionError("runtime install prohibited"))):
                with self.assertRaisesRegex(RuntimeError, "发布文件"):
                    frontend_build.ensure_frontend()

    def test_watchdog_tracks_backend_without_watching_build_artifacts(self):
        snapshot = watchdog_runner.source_snapshot()
        self.assertIn(watchdog_runner.ADMIN_DIR / "routes.py", snapshot)
        self.assertIn(watchdog_runner.ADMIN_DIR / "statements.sql", snapshot)
        reloader = watchdog_runner.ServiceReloader(Path("launcher.py"), 53184, mock.Mock())
        event = mock.Mock(is_directory=False, event_type="modified", dest_path="")
        event.src_path = str(watchdog_runner.ADMIN_DIR / "routes.py")
        reloader.on_any_event(event)
        self.assertIsNotNone(reloader.changed_at)
        reloader.changed_at = None
        event.src_path = str(watchdog_runner.ADMIN_DIR / "dist" / "assets" / "app.js")
        reloader.on_any_event(event)
        self.assertIsNone(reloader.changed_at)


if __name__ == "__main__":
    unittest.main()
