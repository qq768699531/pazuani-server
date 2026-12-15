"""组合启动账号、新闻、资源和游戏接口。"""

import logging
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

SERVER_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SERVER_DIR / "account_service"))

import app
import character_definitions
import recovery
import service
import story_gifts
from resource_catalog import ResourceCatalog, ResourceHandler
from server_address import SERVER_URL


class ServerHandler(ResourceHandler):
    def loopback_access(self, allow_adb_reverse=False):
        hosts = self.headers.get_all("Host", [])
        server_host = self.server.listener_host
        if (allow_adb_reverse and self.server.server_address[0] == server_host
                and self.client_address[0] == server_host
                and not self.headers.get_all("Origin") and len(hosts) == 1
                and hosts[0].lower() in ("localhost:53164", f"{server_host}:53164")):
            return None
        return super().loopback_access(allow_adb_reverse)


def main():
    runtime = Path(os.environ["PAZUANI_SERVER_RUNTIME"]).resolve()
    runtime.mkdir(parents=True, exist_ok=True)
    port = int(os.environ["PAZUANI_SERVER_PORT"])
    server_url = urlsplit(os.environ.get("PAZUANI_SERVER_ROOT_URL", SERVER_URL.geturl()))
    server_host = server_url.hostname
    if server_host is None:
        raise ValueError("服务器 URL 必须包含主机")
    logging.basicConfig(
        filename=runtime / f"resource-candidate-{port}.log",
        encoding="utf-8", level=logging.INFO, format="%(levelname)s: %(message)s",
    )
    logging.getLogger().addHandler(logging.StreamHandler(sys.stdout))
    resource_files = (
        runtime / "resource-root.txt",
        runtime / "AssetList.txt",
        runtime / "AssetListTutorial.txt",
    )
    present_resources = [path.exists() for path in resource_files]
    if any(present_resources) and not all(present_resources):
        raise FileNotFoundError("resource-root.txt and both asset lists must be configured together")
    if all(present_resources):
        if not all(path.is_file() for path in resource_files):
            raise FileNotFoundError("resource catalog files must be regular files")
        resource_root_value = resource_files[0].read_text(encoding="utf-8").strip()
        if not resource_root_value:
            raise ValueError("resource root must not be empty")
        resource_root = Path(resource_root_value)
        catalog = ResourceCatalog(resource_root, {
            "AssetListTutorial.txt": resource_files[2],
            "AssetList_android.txt": resource_files[1],
        })
    else:
        catalog = ResourceCatalog()

    cipher_key = runtime / "original-cipher.key"
    signature_key = runtime / "original-signature.key"
    if cipher_key.exists() != signature_key.exists():
        raise FileNotFoundError("both original protocol key files must be present together")
    service_config = dict(os.environ)
    for name in (
        "PAZUANI_ORIGINAL_CIPHER_KEY_FILE",
        "PAZUANI_ORIGINAL_SIGNATURE_KEY_FILE",
        "PAZUANI_ORIGINAL_APP_VERSION",
    ):
        service_config.pop(name, None)
    if cipher_key.exists():
        service_config.update({
            "PAZUANI_ORIGINAL_CIPHER_KEY_FILE": str(cipher_key),
            "PAZUANI_ORIGINAL_SIGNATURE_KEY_FILE": str(signature_key),
            "PAZUANI_ORIGINAL_APP_VERSION": "63000",
        })
    db = runtime / f"resource-candidate-{port}.sqlite"
    character_catalog_path = os.environ.get("PAZUANI_CHARACTER_CATALOG")
    if character_catalog_path is None:
        character_catalog_path = character_definitions.DEFAULT_CATALOG
        logging.warning("Using bundled provisional character definitions; original roster and "
                        "skill mappings are unverified. Only observed character identities are included.")
    signed_protocol_address = app.signed_protocol_address
    app.signed_protocol_address = lambda address: address == (server_host, port)
    server = app.AccountServer(
        (server_host, port), str(db),
        original_config=service.load_config(service_config),
        signed_protocol_enabled=True,
        character_catalog=service.load_character_catalog(character_catalog_path),
        character_placeholder_defaults=True,
        story_gift_catalog=story_gifts.load_catalog(os.environ.get("PAZUANI_STORY_GIFTS")),
        restaurant_sample_rules=True, character_inventory_enabled=True,
        recovery_rules=recovery.load_rules(os.environ),
    )
    server.resource_catalog = catalog
    server.listener_host = server_host
    server.RequestHandlerClass = ServerHandler
    if not all(present_resources):
        logging.info("No resource catalog configured; asset routes are unavailable.")
    if not cipher_key.exists():
        logging.info("Original protocol keys are not configured; signed protocol routes return 503.")
    logging.info("Server listening on %s", server_url._replace(netloc=f"{server_host}:{port}").geturl())
    try:
        server.serve_forever()
    finally:
        server.server_close()
        app.signed_protocol_address = signed_protocol_address


if __name__ == "__main__":
    main()
