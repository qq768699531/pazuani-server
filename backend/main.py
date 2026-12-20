"""组合启动账号、新闻、资源和游戏接口。"""

import logging
import ipaddress
import sys
import threading
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SERVER_DIR / "account"))

import account_server
from admin import atlas, routes as admin
from admin import preview as admin_preview
from admin.frontend_build import ensure_frontend
from database import definitions as definition_database
import database
import database.core
import service
import story_gifts
import tutorial_catalog
from resource_catalog import ResourceHandler, load_runtime_catalog
from database.paths import DatabasePaths, same_database
from server_address import SERVER_HOST, SERVER_PORT, SERVER_URL, admin_urls, configured_lan_host


class ServerHandler(admin.AdminHandler, ResourceHandler):
    def loopback_access(self, allow_adb_reverse=False):
        hosts = self.headers.get_all("Host", [])
        server_host = self.server.listener_host
        if (allow_adb_reverse and self.server.server_address[0] == server_host
                and ipaddress.ip_address(self.client_address[0]).is_loopback
                and not self.headers.get_all("Origin") and len(hosts) == 1
                and hosts[0].lower() in ("localhost:53164", "127.0.0.1:53164")):
            return None
        return super().loopback_access(allow_adb_reverse)


def main(runtime=None, port=SERVER_PORT, character_catalog_path=None, recovery_rules=None):
    runtime = Path(runtime if runtime is not None else SERVER_DIR.parent / "runtime").resolve()
    runtime.mkdir(parents=True, exist_ok=True)
    ensure_frontend()
    lan_host = configured_lan_host(runtime)
    server_host = "0.0.0.0" if lan_host else SERVER_HOST
    resource_root, catalog = load_runtime_catalog(runtime)
    cipher_key = runtime / "original-cipher.key"
    signature_key = runtime / "original-signature.key"
    if cipher_key.exists() != signature_key.exists():
        raise FileNotFoundError("both original protocol key files must be present together")
    original_config = service.load_config(cipher_key, signature_key, 63000) if cipher_key.exists() else None
    definitions = Path(character_catalog_path) if character_catalog_path is not None else runtime / "definitions.sqlite"
    users = runtime / "users.sqlite"
    mysql = None
    if (runtime / "private" / "mysql.enabled").exists():
        from database.mysql_store import Pool
        mysql = Pool.from_runtime(runtime)
        mysql.verify()
    db = DatabasePaths(users, definitions, mysql)
    if any(same_database(path, definition_database.DEFAULT_PATH)
           for path in (db.users, db.definitions)):
        raise ValueError("the bootstrap database cannot be used as the live database")
    legacy = runtime / "game.sqlite"
    if any(same_database(path, legacy) for path in (db.users, db.definitions)):
        raise ValueError("legacy game.sqlite cannot be used as a live two-database file")
    if (mysql or users.exists()) and not db.definitions.exists():
        raise ValueError("user database exists but definition database is missing; "
                         "verify the deployment pair before restarting; no database was created")
    if not mysql and db.definitions.exists() and not users.exists():
        raise ValueError("definition database exists but user database is missing; "
                         "verify the deployment pair before restarting; no database was created")
    logging.basicConfig(
        filename=runtime / f"resource-candidate-{port}.log",
        encoding="utf-8", level=logging.INFO, format="%(levelname)s: %(message)s",
    )
    logging.getLogger().addHandler(logging.StreamHandler(sys.stdout))
    definition_database.initialize(db.definitions)
    if mysql is None:
        database.core.initialize_user_database(db.users)
    else:
        logging.info("玩家数据使用 MySQL，游戏定义使用 SQLite")
    characters = service.load_character_catalog(db.definitions)
    tutorials = tutorial_catalog.load(db, characters)
    story_characters = service.load_story_character(db)
    private = runtime / "private"
    diagnostic_path = private / "requests.jsonl" if (private / "enable-diagnostics").is_file() else None
    if diagnostic_path is not None and not diagnostic_path.is_file():
        raise FileNotFoundError("诊断日志文件不存在，未启动服务。")
    if lan_host and diagnostic_path is not None:
        raise ValueError("request diagnostics cannot be enabled with LAN administration")
    gifts = story_gifts.load_catalog(db)
    preview_catalog = catalog
    preview_metadata = admin_preview.metadata_path(runtime, resource_root)
    preview_atlas_root = admin_preview.atlas_root(runtime, resource_root)
    signed_protocol_address = account_server.signed_protocol_address
    account_server.signed_protocol_address = lambda address: address == (server_host, port)
    server = None
    try:
        server = account_server.AccountServer(
            (server_host, port), db,
            original_config=original_config,
            signed_protocol_enabled=True,
            character_catalog=characters,
            story_characters=story_characters,
            character_placeholder_defaults=True,
            story_gift_catalog=gifts,
            restaurant_sample_rules=True, character_inventory_enabled=True,
            recovery_rules=recovery_rules,
            tutorial_definitions=tutorials,
            diagnostic_path=diagnostic_path,
        )
        server.initialize_helpers()
        server.resource_catalog = catalog
        server.initialize_guide_pools()
        server.listener_host = server_host
        server.admin_lan_host = lan_host
        server.admin_lock = threading.Lock()
        server.preview_lock = threading.Lock()
        server.preview_catalog = preview_catalog
        atlas.publish(server, characters)
        server.preview_metadata = preview_metadata
        server.preview_atlas_root = preview_atlas_root
        server.RequestHandlerClass = ServerHandler
        if resource_root is not None:
            admin_preview.prewarm(preview_metadata)
        for url in admin_urls(runtime, port):
            logging.info("管理后台: %s", url)
        logging.info("服务器接入地址: %s",
                     SERVER_URL._replace(netloc=f"{SERVER_HOST}:{port}").geturl())
        server.serve_forever()
    finally:
        try:
            if server is not None:
                server.server_close()
            if mysql:
                mysql.close()
        finally:
            admin_preview.shutdown()
            account_server.signed_protocol_address = signed_protocol_address


if __name__ == "__main__":
    main()
