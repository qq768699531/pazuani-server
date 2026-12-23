"""组合启动账号、新闻、资源和游戏接口。"""

from contextlib import closing, contextmanager
import logging
import argparse
import sys
import threading
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]

from game import account_server
from game.admin import atlas, routes as admin
from game.admin import preview as admin_preview
from game.admin.frontend_build import ensure_frontend
from database.mysql_store import Pool
from game import service
from game import story_gifts
from game import tutorial_catalog
from game.resource_catalog import ResourceHandler, load_runtime_catalog
from database.paths import MySQLDatabase
from game.config import Settings, configure


class ServerHandler(admin.AdminHandler, ResourceHandler):
    """One listener, with separate access policies for management and gameplay."""


@contextmanager
def _mysql_database(runtime):
    with closing(Pool.from_runtime(runtime)) as pool:
        pool.ensure_runtime_tables()
        pool.verify()
        yield MySQLDatabase(pool, runtime)


def main(runtime=None, recovery_rules=None):
    directory = Path(runtime if runtime is not None else SERVER_DIR.parent / "runtime").resolve()
    return _run(directory, Settings.load(directory), recovery_rules, _mysql_database)


def _run(runtime, settings, recovery_rules, open_database):
    runtime = Path(runtime if runtime is not None else SERVER_DIR.parent / "runtime").resolve()
    runtime.mkdir(parents=True, exist_ok=True)
    ensure_frontend()
    resource_root, catalog = load_runtime_catalog(runtime)
    cipher_key = runtime / "original-cipher.key"
    signature_key = runtime / "original-signature.key"
    if cipher_key.exists() != signature_key.exists():
        raise FileNotFoundError("both original protocol key files must be present together")
    original_config = service.load_config(cipher_key, signature_key, 63000) if cipher_key.exists() else None
    with open_database(runtime) as db:
        _serve(runtime, settings, recovery_rules, db, resource_root, catalog, original_config)


def _serve(runtime, settings, recovery_rules, db, resource_root, catalog, original_config):
    listener = settings.game.address
    port = listener[1]
    logging.basicConfig(
        filename=runtime / f"resource-candidate-{port}.log",
        encoding="utf-8", level=logging.INFO, format="%(levelname)s: %(message)s",
    )
    logging.getLogger().addHandler(logging.StreamHandler(sys.stdout))
    characters = service.load_character_catalog(db)
    tutorials = tutorial_catalog.load(db, characters)
    story_characters = service.load_story_character(db)
    private = runtime / "private"
    diagnostic_path = private / "requests.jsonl" if (private / "enable-diagnostics").is_file() else None
    if diagnostic_path is not None and not diagnostic_path.is_file():
        raise FileNotFoundError("诊断日志文件不存在，未启动服务。")
    gifts = story_gifts.load_catalog(db)
    preview_catalog = catalog
    preview_metadata = admin_preview.metadata_path(runtime, resource_root)
    preview_atlas_root = admin_preview.atlas_root(runtime, resource_root)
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
        server.game_endpoint = settings.game
        server.admin_endpoint = settings.admin
        server.admin_lock = threading.Lock()
        server.preview_lock = threading.Lock()
        server.preview_catalog = preview_catalog
        atlas.publish(server, characters)
        server.preview_metadata = preview_metadata
        server.preview_atlas_root = preview_atlas_root
        server.RequestHandlerClass = ServerHandler
        if resource_root is not None:
            admin_preview.prewarm(preview_metadata)
        logging.info("管理后台: %s/admin/", settings.admin.origins[0])
        logging.info("服务器接入地址: %s", settings.game.origins[0])
        server.serve_forever()
    finally:
        try:
            if server is not None:
                server.server_close()
        finally:
            admin_preview.shutdown()


def cli():
    parser = argparse.ArgumentParser(prog="pazuani-server", description="Pazuani server")
    parser.add_argument("command", choices=("configure", "check", "serve"))
    parser.add_argument("--runtime", required=True, type=Path)
    args = parser.parse_args()
    runtime = args.runtime.resolve()
    if args.command == "configure":
        configure(runtime)
    elif args.command == "check":
        Settings.load(runtime)
        ensure_frontend()
        with closing(Pool.from_runtime(runtime)) as pool:
            pool.verify()
        print("HTTP configuration, admin and MySQL verified")
    else:
        try:
            main(runtime)
        except KeyboardInterrupt:
            logging.info("Server stopped")
