"""Account HTTP server and database initialization."""

import ipaddress
import json
import logging
import socket
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import character_inventory
import database
import database.player
import evolution_inventory
import gacha
import mail
import preferences
import recovery
import restaurant
import story_gifts
import wallet
from account_handler import AccountHandler, _logged_errors, error_diagnostic, signed_protocol_address


class AccountServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, db, original_config=None, signed_protocol_enabled=False,
                 character_catalog=None, character_placeholder_defaults=False, story_gift_catalog=None,
                 restaurant_sample_rules=False, character_inventory_enabled=False,
                 recovery_rules=None, tutorial_definitions=None, diagnostic_path=None,
                 collection_user_path=None, story_characters=None):
        self.db = db
        self.original_config = original_config
        self.signed_protocol_enabled = signed_protocol_enabled
        self.character_catalog = character_catalog
        self.story_characters = story_characters
        self.tutorial_definitions = tutorial_definitions
        self.character_placeholder_defaults = character_placeholder_defaults
        self.restaurant_sample_rules = restaurant_sample_rules
        self.character_inventory_enabled = character_inventory_enabled
        self.recovery_rules = recovery_rules
        self.story_gift_catalog = story_gift_catalog if story_gift_catalog is not None else {}
        self.diagnostic_stream = None
        self.collection_override_user = None
        if signed_protocol_enabled and not signed_protocol_address(address):
            raise ValueError("signed protocol mode requires 127.0.0.1:53164 or 127.0.0.1:53165")
        if character_placeholder_defaults and not signed_protocol_enabled:
            raise ValueError("character test defaults require restricted compatibility mode")
        if restaurant_sample_rules and not signed_protocol_enabled:
            raise ValueError("restaurant test defaults require restricted compatibility mode")
        if character_inventory_enabled and not signed_protocol_enabled:
            raise ValueError("character inventory test requires restricted compatibility mode")
        if recovery_rules is not None and (not signed_protocol_enabled or not isinstance(recovery_rules, recovery.Rules)):
            raise ValueError("recovery rules require restricted compatibility mode")
        if collection_user_path:
            path = Path(collection_user_path)
            if not signed_protocol_enabled or not path.is_absolute():
                raise ValueError("full collection requires restricted compatibility mode and an absolute user file")
            path = path.resolve(strict=True)
            repository = Path(__file__).resolve().parents[2]
            if (not path.is_file() or Path(__file__).resolve().parents[1] in path.parents
                    or ((repository / ".git").exists() and repository in path.parents)):
                raise ValueError("full collection user file must be outside the repository")
            user = path.read_text(encoding="utf-8").strip()
            if not user or len(user) > 256 or "\n" in user or "\r" in user:
                raise ValueError("invalid full collection test user")
            self.collection_override_user = user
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
            schema_started = time.perf_counter()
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
            logging.info("启动耗时 phase=database_initialization seconds=%.3f",
                         time.perf_counter() - schema_started)
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        super().__init__(address, AccountHandler)
        if diagnostic_path:
            try:
                self.diagnostic_stream = path.open("a", encoding="utf-8")
            except OSError:
                super().server_close()
                raise
            self.diagnostic_lock = threading.Lock()

    def server_close(self):
        super().server_close()
        if self.diagnostic_stream is not None:
            self.diagnostic_stream.close()

    def handle_error(self, request, client_address):
        error = sys.exc_info()[1]
        if getattr(_logged_errors, "error", None) is not error:
            logging.error("HTTP connection error details=%s", json.dumps(
                error_diagnostic(error, error.__traceback__), ensure_ascii=True, separators=(",", ":")))
        _logged_errors.error = None
