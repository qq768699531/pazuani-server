import http.client
import json
from pathlib import Path
import tempfile
from threading import Thread
from unittest import TestCase, mock
from http.server import HTTPServer

from database.mysql_store import Pool
from game import launcher
from game.config import Settings, configure
from game.resource_catalog import ResourceCatalog
from game.service import VERSION_PATH
from .isolated_server import endpoint


def settings_data():
    return dict(bind="127.0.0.1", public_origin="http://play.example",
                trusted_proxies=["127.0.0.1"], networks=["192.0.2.0/24"])


class ConfigTests(TestCase):
    def test_one_http_listener_and_shared_network_policy(self):
        settings = Settings.parse(settings_data())
        self.assertEqual(settings.game.address, ("127.0.0.1", 80))
        self.assertEqual(settings.game.origins, ("http://play.example",))
        self.assertTrue(settings.game.accepts("192.0.2.2", "play.example"))
        self.assertTrue(settings.game.accepts("192.0.2.2", "play.example:80"))
        self.assertFalse(settings.game.accepts("192.0.2.2", "play.example:1234"))
        self.assertFalse(settings.game.accepts("198.51.100.1", "play.example"))
        for field, value in (("port", 0), ("port", True), ("networks", []), ("bind", "invalid"),
                             ("public_origin", "https://example.org/path"), ("trusted_proxies", None),
                             ("trusted_proxies", ["0.0.0.0/0"])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                Settings.parse(dict(settings_data(), **{field: value}))

    def test_direct_http_ignores_forwarded_identity(self):
        with self.assertRaises(ValueError):
            Settings.parse(dict(settings_data(), trusted_proxies=[], public_origin="https://play.example"))
        with HTTPServer(("127.0.0.1", 0), launcher.ServerHandler) as game:
            settings = Settings.parse(dict(settings_data(), trusted_proxies=[], networks=["127.0.0.1/32"]))
            game.trusted_proxies = settings.trusted_proxies
            game.game_endpoint = settings.game
            game.resource_catalog = ResourceCatalog()
            game.preview_catalog = game.resource_catalog
            game.original_config = None
            game.signed_protocol_enabled = True
            thread = Thread(target=game.serve_forever, args=(0.02,))
            thread.start()
            def get(path, **headers):
                conn = http.client.HTTPConnection(*game.server_address, timeout=3)
                try:
                    conn.request("GET", path, headers={"Host": "play.example", **headers})
                    return conn.getresponse().status
                finally:
                    conn.close()
            try:
                self.assertEqual(get("/news"), 200)
                self.assertEqual(get("/admin/api/character-versions"), 200)
                forged = {"X-Real-IP": "192.0.2.1", "X-Forwarded-Proto": "https"}
                self.assertEqual(get("/news", **forged), 200)
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(get("/news", Host="other.example"), 400)
                    game.game_endpoint = Settings.parse(dict(settings_data(), trusted_proxies=[])).game
                    self.assertEqual(get("/admin/api/character-versions", **forged), 403)
            finally:
                game.shutdown()
                thread.join()

    def test_configure_and_check_without_enable_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp)
            inputs = ["192.0.2.1", "", "http://game.example", "192.0.2.2", "192.0.2.0/24",
                      "127.0.0.1", "app"]
            with mock.patch("builtins.input", side_effect=inputs), mock.patch("getpass.getpass", return_value="secret"):
                configure(runtime)
            self.assertEqual(Settings.load(runtime).game.address, ("192.0.2.1", 80))
            private = runtime / "private"
            self.assertNotIn("secret", (private / "mysql.json").read_text())
            with mock.patch("sys.argv", ["game", "check", "--runtime", tmp]), \
                    mock.patch.object(Pool, "verify") as verify:
                launcher.cli()
                verify.assert_called_once()
            self.assertEqual(Pool.from_runtime(runtime)._options["port"], 3306)
            mysql = private / "mysql.json"
            mysql.write_text(json.dumps(dict(host="db.example.org", port=3306, user="game")))
            with self.assertRaises(FileNotFoundError):
                Pool.from_runtime(runtime)
            with mock.patch("database.mysql_store.ssl.create_default_context") as context:
                pool = Pool.from_runtime(runtime)
                context.assert_called_once_with(cafile=str(private / "mysql-ca.pem"))
                self.assertTrue(pool._options["ssl_verify_identity"])
                self.assertTrue(pool._options["ssl_verify_cert"])
                pool.close()

    def test_game_and_admin_share_port_and_proxy_policy(self):
        def get(server, path, host, **extra):
            conn = http.client.HTTPConnection(*server.server_address, timeout=3)
            try:
                conn.request("GET", path, headers={"Host": host, "X-Real-IP": "127.0.0.1",
                                                   "X-Forwarded-Proto": "http", **extra})
                result = conn.getresponse()
                result.read()
                return result.status
            finally:
                conn.close()

        with HTTPServer(("127.0.0.1", 0), launcher.ServerHandler) as game:
            game.trusted_proxies = ("127.0.0.1",)
            game.resource_catalog = ResourceCatalog()
            game.preview_catalog = game.resource_catalog
            game.game_endpoint = endpoint(game.server_port)
            game.original_config = None
            game.signed_protocol_enabled = True
            thread = Thread(target=game.serve_forever, args=(0.02,))
            thread.start()
            try:
                host = f"127.0.0.1:{game.server_port}"
                self.assertEqual(get(game, "/admin", host), 303)
                self.assertEqual(get(game, "/admin/api/character-versions", host), 200)
                self.assertEqual(get(game, "/news", host), 200)
                game.game_endpoint = endpoint(game.server_port, network="192.0.2.0/24")
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(get(game, "/admin/api/character-versions", host), 403)
                    self.assertEqual(get(game, "/news", host), 403)
                    self.assertEqual(get(game, VERSION_PATH, "other.example"), 400)
                    settings = Settings.parse(dict(settings_data(), public_origin="https://play.example:443",
                                                   port=game.server_port))
                    game.game_endpoint = settings.game
                    host = "play.example:443"
                    headers = {"X-Real-IP": "192.0.2.2", "X-Forwarded-Proto": "https",
                               "X-Forwarded-For": "192.0.2.1"}
                    self.assertEqual(get(game, "/news", host, **headers), 200)
                    self.assertEqual(get(game, "/admin", host, **headers), 303)
                    headers["X-Real-IP"] = "198.51.100.1"
                    self.assertEqual(get(game, "/admin/api/character-versions", host, **headers), 403)
                    headers["X-Real-IP"] = "192.0.2.1"
                    self.assertEqual(get(game, "/admin/api/character-versions", host, **headers), 200)
                    for bad in ({"X-Real-IP": "192.0.2.1, 192.0.2.2"}, {"x-real-ip": "192.0.2.1"},
                                {"X-Forwarded-Proto": "http"}, {"x-forwarded-proto": "https"}):
                        self.assertEqual(get(game, "/admin/api/character-versions", host, **(headers | bad)), 400)
                    game.trusted_proxies = ("198.51.100.9",)
                    self.assertEqual(get(game, "/admin/api/character-versions", host, **headers), 403)
                    self.assertEqual(get(game, "/news", host, **headers), 403)
            finally:
                game.shutdown()
                thread.join()
