"""Exercise the disposable server lifecycle without starting MySQL."""
import importlib.util
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event
import unittest
from unittest.mock import patch

from tools import regress


class InstanceTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("isolated_mysql", Path(__file__).with_name("mysql_instance.py"))
        self.mysql = m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.enterContext(patch.dict(m.os.environ, PAZUANI_TEST_MYSQLD="fake-mysqld"))
        self.register = self.enterContext(patch.object(m.atexit, "register"))
        self.enterContext(patch.object(m.atexit, "unregister"))
        self.initialize = self.enterContext(patch.object(m.subprocess, "run"))
        self.spawn = self.enterContext(patch.object(m.subprocess, "Popen"))
        self.spawn.return_value.poll.return_value = None
        self.connect = self.enterContext(patch.object(m.pymysql, "connect"))
        self.pool = self.enterContext(patch.object(m, "ResearchPool"))
        self.enterContext(patch.object(m.mysql_definitions, "initialize_schema"))
        self.seed = self.enterContext(patch.object(m.initial_data, "prepare"))

    def root(self):
        return Path(self.initialize.call_args.args[0][2].split("=", 1)[1]).parent

    def test_seed_failure_releases_resources_and_stops_reconstruction(self):
        self.seed.side_effect = ValueError("broken seed")
        with self.assertRaisesRegex(ValueError, "broken seed"):
            self.mysql.instance()
        self.pool.return_value.close.assert_called_once()
        self.connect.return_value.close.assert_called_once()
        self.spawn.return_value.wait.assert_called_once()
        self.assertFalse(self.root().exists())
        self.register.assert_not_called()
        for request in (self.mysql.instance, self.mysql.Instance):
            with self.assertRaises(RuntimeError):
                request()
        self.initialize.assert_called_once()

    def test_partial_start_without_admin_terminates_only_owned_child(self):
        self.connect.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.mysql.Instance(binlog=True)
        self.spawn.return_value.terminate.assert_called_once()
        self.spawn.return_value.wait.assert_called_once()
        self.assertFalse(self.root().exists())

    def test_concurrent_requests_share_one_start_even_on_failure(self):
        ready = Barrier(3)
        release = Event()

        def request():
            ready.wait(timeout=5)
            return self.mysql.instance()

        def fail(*args, **kwargs):
            release.wait(timeout=5)
            raise RuntimeError("initialize failed")

        self.initialize.side_effect = fail
        with ThreadPoolExecutor(2) as workers:
            requests = [workers.submit(request) for _ in range(2)]
            ready.wait(timeout=5)
            release.set()
            for future in requests:
                with self.assertRaises(RuntimeError):
                    future.result(timeout=5)
        self.initialize.assert_called_once()
        self.spawn.assert_not_called()
        self.assertFalse(self.root().exists())

    def test_shared_and_explicit_lifetimes_are_distinct(self):
        isolated = self.mysql.Instance(binlog=True)
        self.assertIn("--log-bin=mysql-bin", self.spawn.call_args.args[0])
        with self.assertRaises(RuntimeError):
            self.mysql.instance()
        isolated.close()
        isolated.close()
        self.spawn.return_value.wait.assert_called_once()
        with ThreadPoolExecutor(4) as workers:
            servers = list(workers.map(lambda _: self.mysql.instance(), range(4)))
        self.addCleanup(servers[0].close)
        self.assertTrue(all(server is servers[0] for server in servers))
        self.assertIsNot(servers[0], isolated)
        self.assertEqual(self.initialize.call_count, 2)
        self.assertIn("--skip-log-bin", self.spawn.call_args.args[0])

    def test_failed_schema_copy_closes_shared_server_and_blocks_retry(self):
        server = self.mysql.instance()
        cursor = server.admin.cursor.return_value.__enter__.return_value
        cursor.execute.side_effect = [ValueError("broken copy"), None]
        with self.assertRaisesRegex(ValueError, "broken copy"):
            self.mysql.test_db(self.root() / "slot")
        self.assertFalse(self.root().exists())
        with self.assertRaises(RuntimeError):
            self.mysql.instance()
        self.initialize.assert_called_once()

    def test_dead_shared_server_is_not_replaced(self):
        server = self.mysql.instance()
        server.process.poll.return_value = 1
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                self.mysql.instance()
        self.initialize.assert_called_once()
        self.assertFalse(self.root().exists())

    def test_runner_stops_before_next_case(self):
        later = Event()

        def broken():
            raise RuntimeError("seed failure")

        suite = unittest.TestSuite([unittest.FunctionTestCase(broken), unittest.FunctionTestCase(later.set)])
        result = regress.run(suite, stream=io.StringIO())
        self.assertFalse(result.wasSuccessful())
        self.assertFalse(later.is_set())
