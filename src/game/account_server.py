"""Account HTTP server and database initialization."""

import ipaddress
import json
import logging
import socket
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from game import account_deletion
from game import character_inventory
import database
import database.player
from game import evolution_inventory
from game import gacha
from game import mail
from game import preferences
from game import recovery
from game import restaurant
from game import story_gifts
from game import wallet
from game.account_handler import AccountHandler, _logged_errors, error_diagnostic


def signed_protocol_address(address):
    host, port = address
    return bool(ipaddress.IPv4Address(host)) and type(port) is int and 1 <= port <= 65535


class AccountServer(ThreadingHTTPServer):
    daemon_threads = True
    drain_timeout = 10  # Matches AccountHandler socket timeout.

    def __init__(self, address, db, original_config=None, signed_protocol_enabled=False,
                 character_catalog=None, character_placeholder_defaults=False, story_gift_catalog=None,
                 character_inventory_enabled=False,
                 recovery_rules=None, tutorial_definitions=None, diagnostic_path=None,
                 story_characters=None, *, configured_address=None):
        self.db = db
        self.original_config = original_config
        self.signed_protocol_enabled = signed_protocol_enabled
        self.character_catalog = character_catalog
        self.story_characters = story_characters
        self.tutorial_definitions = tutorial_definitions
        self.character_placeholder_defaults = character_placeholder_defaults
        self.character_inventory_enabled = character_inventory_enabled
        self.recovery_rules = recovery_rules
        self.story_gift_catalog = story_gift_catalog if story_gift_catalog is not None else {}
        self.diagnostic_stream = None
        self.diagnostic_lock = threading.Lock()
        self._requests = threading.Condition()
        self._active = set()
        self._closing = False
        if signed_protocol_enabled:
            if configured_address is not None and address != configured_address:
                raise ValueError("signed protocol listener does not match configuration")
            if configured_address is None and not signed_protocol_address(address):
                raise ValueError("signed protocol mode requires an explicit IPv4 address and port")
        if character_placeholder_defaults and not signed_protocol_enabled:
            raise ValueError("character test defaults require restricted compatibility mode")
        if character_inventory_enabled and not signed_protocol_enabled:
            raise ValueError("character inventory test requires restricted compatibility mode")
        if recovery_rules is not None and (not signed_protocol_enabled or not isinstance(recovery_rules, recovery.Rules)):
            raise ValueError("recovery rules require restricted compatibility mode")
        if diagnostic_path:
            path = Path(diagnostic_path)
            if (not signed_protocol_enabled or not ipaddress.ip_address(address[0]).is_loopback
                    or not path.is_absolute()):
                raise ValueError("diagnostic log requires restricted compatibility mode and an absolute path")
            path = path.resolve(strict=True)
            repository = Path(__file__).resolve().parents[2]
            if (not path.is_file() or Path(__file__).resolve().parents[1] in path.parents
                    or ((repository / ".git").exists() and repository in path.parents)):
                raise ValueError("diagnostic log must be an existing file outside the repository")
        if signed_protocol_enabled:
            database.player.initialize_saves(db)
            character_inventory.initialize(db)
            gacha.initialize(db)
            preferences.initialize(db)
            restaurant.initialize(db)
            wallet.initialize(db)
            mail.initialize(db)
            evolution_inventory.initialize(db)
            story_gifts.initialize(db)
            recovery.initialize(db)
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        super().__init__(address, AccountHandler)
        if diagnostic_path:
            try:
                self.diagnostic_stream = path.open("a", encoding="utf-8")
            except OSError:
                super().server_close()
                raise

    def serve_forever(self, poll_interval=0.5):
        if not self.signed_protocol_enabled:
            return super().serve_forever(poll_interval)
        stop = threading.Event()
        worker = threading.Thread(target=account_deletion.sweep, args=(self.db, stop), daemon=True)
        worker.start()
        try:
            super().serve_forever(poll_interval)
        finally:
            stop.set()
            worker.join()

    def initialize_guide_pools(self):
        gacha.seed_guide_pools(self.db, self.character_catalog)

    def initialize_helpers(self):
        character_inventory.initialize_helpers(self.db, self.character_catalog)

    def process_request(self, request, client_address):
        # Register before spawning. A worker might not start until after close begins.
        with self._requests:
            if not self._closing:
                self._active.add(request)
                super().process_request(request, client_address)
                return
        self.shutdown_request(request)

    def shutdown_request(self, request):
        # ThreadingMixIn and the accept loop both reach this on a failed request.
        try:
            super().shutdown_request(request)
        finally:
            with self._requests:
                self._active.discard(request)
                self._requests.notify_all()

    def server_close(self):
        with self._requests:
            self._closing = True
        super().server_close()
        with self._requests:
            if not self._requests.wait_for(lambda: not self._active, timeout=self.drain_timeout):
                logging.warning("HTTP shutdown timed out with %d active requests", len(self._active))
        with self.diagnostic_lock:
            if self.diagnostic_stream is not None and not self.diagnostic_stream.closed:
                self.diagnostic_stream.close()

    def handle_error(self, request, client_address):
        error = sys.exc_info()[1]
        if getattr(_logged_errors, "error", None) is not error:
            logging.error("HTTP connection error details=%s", json.dumps(
                error_diagnostic(error, error.__traceback__), ensure_ascii=True, separators=(",", ":")))
        _logged_errors.error = None
