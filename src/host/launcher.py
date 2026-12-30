"""组合启动游戏服务和管理后台。"""

import argparse
import ipaddress
import logging
import sys
from contextlib import closing, contextmanager
from pathlib import Path

from .config import configure, Settings
from admin import routes
from admin.runtime import configure_admin
from client import service
from database.mysql_store import Pool
from database.paths import MySQLDatabase
from game import character_collection, character_definitions, story_gifts, tutorial_catalog
from resources import preview
from resources.resource_catalog import load_runtime_catalog
from web import account_server
from web.resource_handler import ResourceHandler

SERVER_DIR = Path(__file__).resolve().parents[1]


class ServerHandler(routes.AdminHandler, ResourceHandler):
    """Use the TCP peer directly unless a proxy is explicitly configured."""

    def parse_request(self):
        if not super().parse_request():
            return False
        peer = self.connection.getpeername()[0]
        policy = self.server.game_endpoint
        hosts = self.headers.get_all("Host", [])
        if self.server.trusted_proxies:
            if peer not in self.server.trusted_proxies:
                self.send_error(403)
                return False
            clients = self.headers.get_all("X-Real-IP", [])
            schemes = self.headers.get_all("X-Forwarded-Proto", [])
        else:
            clients, schemes = [peer], ["http"]
        if (len(clients) != 1 or len(hosts) != 1 or len(schemes) != 1
                or f"{schemes[0]}://{policy.authority(hosts[0])}" not in policy.origins):
            self.send_error(400)
            return False
        try:
            client = str(ipaddress.IPv4Address(clients[0]))
        except ValueError:
            self.send_error(400)
            return False
        self.client_address = (client, self.client_address[1])
        return True


@contextmanager
def _mysql_database(runtime, assets):
    with closing(Pool.from_runtime(runtime)) as pool:
        yield MySQLDatabase(pool, runtime, assets)


def main(runtime=None, recovery_rules=None, *, assets=None):
    directory = Path(runtime if runtime is not None else SERVER_DIR.parent / "runtime").resolve()
    return _run(directory, Settings.load(directory), recovery_rules, _mysql_database, assets=assets)


def _run(runtime, settings, recovery_rules, open_database, *, assets=None):
    runtime = Path(runtime if runtime is not None else SERVER_DIR.parent / "runtime").resolve()
    runtime.mkdir(parents=True, exist_ok=True)
    resource_root, catalog = load_runtime_catalog(runtime, assets=assets)
    cipher_key = runtime / "original-cipher.key"
    signature_key = runtime / "original-signature.key"
    if cipher_key.exists() != signature_key.exists():
        raise FileNotFoundError("both original protocol key files must be present together")
    original_config = service.load_config(cipher_key, signature_key, 63000) if cipher_key.exists() else None
    with open_database(runtime, assets or runtime) as db:
        _serve(runtime, settings, recovery_rules, db, resource_root, catalog, original_config)


def _serve(runtime, settings, recovery_rules, db, resource_root, catalog, original_config):
    listener = settings.game.address
    port = listener[1]
    logging.basicConfig(
        filename=runtime / f"resource-candidate-{port}.log",
        encoding="utf-8", level=logging.INFO, format="%(levelname)s: %(message)s",
    )
    logging.getLogger().addHandler(logging.StreamHandler(sys.stdout))
    characters = character_definitions.load(db)
    tutorials = tutorial_catalog.load(db, characters)
    story_characters = character_definitions.load_story_character(db)
    private = runtime / "private"
    diagnostic_path = private / "requests.jsonl" if (private / "enable-diagnostics").is_file() else None
    if diagnostic_path is not None and not diagnostic_path.is_file():
        raise FileNotFoundError("诊断日志文件不存在，未启动服务。")
    gifts = story_gifts.load_catalog(db)
    assets = resource_root.parent if resource_root else runtime
    preview_metadata = preview.metadata_path(assets, resource_root)
    preview_atlas_root = preview.atlas_root(assets, resource_root)
    server = None
    try:
        server = account_server.AccountServer(
            listener, db, configured_address=listener,
            original_config=original_config,
            signed_protocol_enabled=True,
            character_catalog=characters,
            story_characters=story_characters,
            character_placeholder_defaults=False,
            story_gift_catalog=gifts,
            character_inventory_enabled=True,
            recovery_rules=recovery_rules,
            tutorial_definitions=tutorials,
            diagnostic_path=diagnostic_path,
        )
        server.resource_catalog = catalog
        if server.new_draw_pools:
            server.initialize_guide_pools()
        server.trusted_proxies = settings.trusted_proxies
        server.game_endpoint = settings.game
        server.character_catalog = character_collection.project(characters, server.resource_catalog)
        configure_admin(server, runtime, preview_metadata, preview_atlas_root)
        server.RequestHandlerClass = ServerHandler
        if resource_root is not None:
            preview.prewarm(preview_metadata)
        logging.info("管理后台: %s/admin/", settings.game.origins[0])
        logging.info("服务器接入地址: %s", settings.game.origins[0])
        server.serve_forever()
    finally:
        try:
            if server is not None:
                server.server_close()
        finally:
            preview.shutdown()


# 首次使用先 configure，再对空库 initialize。已有库只需 check 和 serve。
# 升级保留运行目录内的密钥、监听配置和资源版本。服务程序目录可独立替换。
def cli(*, assets=None, default_runtime=None):
    parser = argparse.ArgumentParser(prog="pazuani-server", description="Pazuani server")
    parser.add_argument("command", nargs="?", default="serve", choices=("configure", "initialize", "check", "serve"))
    parser.add_argument("--runtime", required=default_runtime is None, default=default_runtime, type=Path)
    args = parser.parse_args()
    runtime = args.runtime.resolve()
    if args.command == "configure":
        configure(runtime)
    elif args.command in ("initialize", "check"):
        Settings.load(runtime)
        with closing(Pool.from_runtime(runtime)) as pool:
            pool.verify(initialize=args.command == "initialize")
        print("HTTP configuration and MySQL verified")
    else:
        try:
            main(runtime, assets=assets)
        except KeyboardInterrupt:
            logging.info("Server stopped")
