import tempfile
import unittest
from pathlib import Path
from unittest import mock

from admin import frontend_build
import watchdog_runner


class FrontendBuildTests(unittest.TestCase):
    def test_built_release_detects_corruption_without_build_tools(self):
        import shutil

        with tempfile.TemporaryDirectory() as directory:
            dist = Path(directory) / "dist"
            shutil.copytree(frontend_build._DIST, dist)
            with (mock.patch.object(frontend_build, "_DIST", dist),
                  mock.patch("subprocess.run", side_effect=AssertionError("runtime build prohibited")),
                  mock.patch("shutil.which", side_effect=AssertionError("runtime Node lookup prohibited"))):
                frontend_build.ensure_frontend()
                asset = next((dist / "assets").glob("*.js"))
                asset.write_bytes(b"changed")
                with self.assertRaisesRegex(RuntimeError, "发布文件"):
                    frontend_build.ensure_frontend()
                asset.unlink()
                with self.assertRaisesRegex(RuntimeError, "发布文件"):
                    frontend_build.ensure_frontend()

    def test_missing_assets_report_failure_without_installing_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            with (mock.patch.object(frontend_build, "_DIST", Path(directory)),
                  mock.patch("subprocess.run", side_effect=AssertionError("runtime install prohibited"))):
                with self.assertRaisesRegex(RuntimeError, "frontend.*npm ci.*npm run build"):
                    frontend_build.ensure_frontend()

    def test_watchdog_tracks_backend_without_watching_build_artifacts(self):
        snapshot = watchdog_runner.source_snapshot()
        self.assertIn(watchdog_runner.ADMIN_DIR / "routes.py", snapshot)
        self.assertIn(watchdog_runner.SERVER_DIR / "database" / "admin_statements.sql", snapshot)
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
