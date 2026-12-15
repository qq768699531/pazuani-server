import tempfile
import unittest
from pathlib import Path
from unittest import mock

from admin import frontend_build
import watchdog_runner


class FrontendBuildTests(unittest.TestCase):
    def test_first_start_builds_and_later_starts_reuse_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            frontend, dist = root / "frontend", root / "dist"
            frontend.mkdir()
            for name in ("package.json", "package-lock.json", "vite.config.js", "index.html"):
                (frontend / name).write_text(name, encoding="utf-8")
            def run(args, cwd, check):
                self.assertEqual(cwd, frontend)
                self.assertTrue(check)
                if args[1] == "ci":
                    (frontend / "node_modules" / "vite" / "bin").mkdir(parents=True)
                    (frontend / "node_modules" / "vite" / "bin" / "vite.js").write_text("", encoding="utf-8")
                if args[1:3] == ["run", "build"]:
                    (dist / "assets").mkdir(parents=True, exist_ok=True)
                    (dist / "index.html").write_text('<script src="/admin/assets/index-ab12.js"></script>', encoding="utf-8")
                    (dist / "assets" / "index-ab12.js").write_text("ok", encoding="utf-8")
            with (mock.patch.object(frontend_build, "_FRONTEND", frontend),
                  mock.patch.object(frontend_build, "_DIST", dist),
                  mock.patch.object(frontend_build.shutil, "which", return_value="npm"),
                  mock.patch.object(frontend_build.subprocess, "run", side_effect=run) as execute):
                frontend_build.ensure_frontend()
                self.assertEqual(execute.call_count, 2)
                (frontend / "index.html").write_text("changed", encoding="utf-8")
                frontend_build.ensure_frontend()
                self.assertEqual(execute.call_count, 3)
                frontend_build.ensure_frontend()
                self.assertEqual(execute.call_count, 3)

    def test_missing_tool_reports_failure_without_modifying_other_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("package.json", "package-lock.json", "vite.config.js", "index.html"):
                (root / name).write_text(name, encoding="utf-8")
            with (mock.patch.object(frontend_build, "_FRONTEND", root),
                  mock.patch.object(frontend_build, "_DIST", root),
                  mock.patch.object(frontend_build.shutil, "which", return_value=None)):
                with self.assertRaisesRegex(RuntimeError, "Node.js"):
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
