"""独立游戏服务及客户端协议入口。"""

import base64
import ipaddress
import json
import logging
import re
import socket
import sqlite3
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import character_detail_simulation
import character_formation_protocol
import character_inventory
import character_synthesis
import character_synthesis_protocol
import character_collection
import evolution_inventory
import gacha
import home_state
import mail
import news
import numeric_rules
import preferences
import recovery
import server_clock
import restaurant
import database
import service
import story_gifts
import tutorial_fixture
import tutorial_catalog
import wallet
import wire_protocol


MAX_BODY = 4096
_logged_errors = threading.local()


def signed_protocol_address(address):
    return address in (("127.0.0.1", 53164), ("127.0.0.1", 53165))


def error_diagnostic(error, tb):
    """Only log messages known to be literal or explicitly constructed from numeric IDs."""
    message = str(error)
    last = tb
    while last and last.tb_next:
        last = last.tb_next
    local = (last is not None
             and Path(last.tb_frame.f_code.co_filename).resolve().parent == Path(__file__).resolve().parent)
    literal = local and message in last.tb_frame.f_code.co_consts
    numeric = local and re.fullmatch(
        r"(?:tutorial selection mapping unavailable: selection|"
        r"complete character definition unavailable: character_id|"
        r"character catalog lookup unavailable: chara_id)=-?[0-9]+", message)
    if isinstance(error, tutorial_catalog.StoryUnavailable):
        message = "tutorial story mapping unavailable"
    elif not literal and not numeric:
        message = "<redacted: exception message may contain private data>"
    frames = []
    for frame in traceback.extract_tb(tb):
        local = Path(frame.filename).resolve().parent == Path(__file__).resolve().parent
        frames.append({"file": Path(frame.filename).name if local else "<external>",
                       "line": frame.lineno, "function": frame.name if local else "<external>"})
    return {"type": type(error).__name__, "message": message, "frames": frames}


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
            database.initialize_saves(db)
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


class AccountHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def handle_one_request(self):
        self.request_handler = "unmatched"
        self.request_body = None
        self.diagnostic_payload = None
        self.error_reason = None
        self.path = ""
        self.headers = None
        _logged_errors.error = None
        try:
            super().handle_one_request()
        except Exception as error:
            self.log_error_detail(None, error)
            _logged_errors.error = error
            raise

    def log_message(self, format, *args):
        # URL 和请求头均可能含有敏感信息。
        pass

    def log_error(self, format, *args):
        error = sys.exc_info()[1]
        if isinstance(error, TimeoutError):
            self.log_error_detail(None, error)

    def log_request(self, code="-", size="-"):
        target = getattr(self, "path", "").partition("?")[0].partition("#")[0]
        method = getattr(self, "command", None) or "-"
        if not re.fullmatch(r"[A-Z]{1,16}|-", method):
            method = "-"
        handler = getattr(self, "request_handler", "unmatched")
        catalog = getattr(getattr(self, "server", None), "resource_catalog", None)
        if handler == "unmatched" and method == "GET" and catalog is not None:
            if target in catalog.files or target in catalog.manifests:
                handler = "resource"
        logging.info("HTTP time=%s method=%s path=%s status=%s handler=%s",
                     server_clock.utc_iso_timestamp(),
                     method, json.dumps(getattr(self, "path", "")), code, handler)
        server = getattr(self, "server", None)
        diagnostic = getattr(server, "diagnostic_stream", None)
        if diagnostic is not None:
            headers = getattr(self, "headers", None)
            body = getattr(self, "request_body", None)
            record = json.dumps({
                "time": server_clock.utc_iso_timestamp(),
                "method": getattr(self, "command", None),
                "target": getattr(self, "path", None),
                "status": code,
                "handler": handler,
                "headers": list(headers.raw_items()) if headers is not None else [],
                "body": body.decode("utf-8", errors="backslashreplace") if body is not None else None,
                "body_base64": base64.b64encode(body).decode("ascii") if body is not None else None,
                "decoded_payload": getattr(self, "diagnostic_payload", None),
            }, ensure_ascii=True, separators=(",", ":"))
            with server.diagnostic_lock:
                diagnostic.write(record + "\n")
                diagnostic.flush()

    def respond(self, status, payload=None):
        if status >= 400:
            self.log_error_detail(status, sys.exc_info()[1], payload)
        body = b"" if payload is None else json.dumps(
            payload, ensure_ascii=True, separators=(",", ":")
        ).encode("utf-8")
        self.send_response(status)
        if payload is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        if body:
            self.wfile.write(body)
        self.close_connection = True

    def log_error_detail(self, status, error=None, payload=None):
        path = getattr(self, "path", "").partition("?")[0].partition("#")[0]
        catalog = getattr(getattr(self, "server", None), "resource_catalog", None)
        known_resource = catalog is not None and (path in catalog.files or path in catalog.manifests)
        if path not in service.IMPLEMENTED_POST_PATHS and path not in (
                service.VERSION_PATH, service.TEMPORARY_CREDENTIAL_PATH, news.NEWS_PATH) and not known_resource:
            path = "<unmatched>"
        details = {"path": path, "handler": getattr(self, "request_handler", "unmatched"),
                   "status": status}
        if known_resource and details["handler"] == "unmatched":
            details["handler"] = "resource"
        caller = sys._getframe(2)
        if Path(caller.f_code.co_filename).resolve().parent == Path(__file__).resolve().parent:
            details["caller"] = {"file": Path(caller.f_code.co_filename).name,
                                 "line": caller.f_lineno, "function": caller.f_code.co_name}
        if getattr(self, "error_reason", None):
            details["reason_code"] = self.error_reason
        if isinstance(payload, dict) and isinstance(payload.get("error"), str):
            details["reason"] = payload["error"]
        if error is not None:
            details["exception"] = error_diagnostic(error, error.__traceback__)
            if isinstance(error, sqlite3.Error):
                details["exception"]["sqlite"] = database.sqlite_diagnostic(error)
            if isinstance(error, tutorial_catalog.StoryUnavailable):
                details["selection"] = error.selection
            if isinstance(error, (character_inventory.FormationUnavailable,
                                  home_state.HomeUnavailable, recovery.RecoveryConflict)):
                details["reason_code"] = error.reason
                if isinstance(error, character_inventory.FormationUnavailable) and error.diagnostics is not None:
                    details["formation"] = error.diagnostics
        request = getattr(self, "diagnostic_payload", None)
        if isinstance(request, dict):
            fields = {
                service.ADV_PART_PATH: ("adv_part_id", "area_id"),
                service.ADV_PLAY_FLAG_PATH: ("adv_part_id", "event_type"),
                service.ADV_PRESENT_LIST_PATH: ("adv_part_id", "event_type"),
                service.ADV_PRESENT_CLAIM_PATH: ("adv_part_id", "event_type"),
                service.SAVE_CREATE_PATH: ("character_id",),
                service.TUTORIAL_CHARACTER_PATH: ("select_chara_no",),
            }.get(path, ())
            for key in fields:
                if type(request.get(key)) is int:
                    details[key] = request[key]
        logging.warning("HTTP error details=%s", json.dumps(details, ensure_ascii=True, separators=(",", ":")))

    def send_error(self, code, message=None, explain=None):
        self.error_reason = "http_parser_rejected_request"
        self.respond(code, {"error": "invalid request"})

    def receive_body(self):
        lengths = self.headers.get_all("Content-Length", [])
        self.request_body = None
        if (not self.headers.get_all("Transfer-Encoding") and len(lengths) == 1
                and re.fullmatch(r"[0-9]{1,10}", lengths[0]) and int(lengths[0]) <= MAX_BODY):
            self.request_body = self.rfile.read(int(lengths[0]))

    def do_POST(self):
        self.receive_body()
        if self.path in service.IMPLEMENTED_POST_PATHS:
            self.request_handler = "signed_protocol"
            self.signed_protocol_post()
            return
        self.error_reason = "post_route_not_implemented"
        self.respond(404, {"error": "not found"})

    def loopback_access(self, allow_adb_reverse=False):
        hosts = self.headers.get_all("Host", [])
        if not ipaddress.ip_address(self.client_address[0]).is_loopback:
            self.error_reason = "client_address_not_loopback"
            return 403
        if self.headers.get_all("Origin"):
            self.error_reason = "origin_header_not_allowed"
            return 403
        if len(hosts) != 1:
            self.error_reason = "host_header_count_must_equal_one"
            return 403
        try:
            host = urlsplit("http://" + hosts[0])
            reverse_port = (allow_adb_reverse and self.server.server_address == ("127.0.0.1", 53165)
                            and host.port == 53164)
            if (not host.hostname or host.username is not None or host.password is not None
                    or host.path or host.query or host.fragment
                    or (host.port != self.server.server_address[1] and not reverse_port)
                    or (host.hostname != "localhost"
                        and not ipaddress.ip_address(host.hostname).is_loopback)):
                raise ValueError
            return None
        except ValueError:
            self.error_reason = "invalid_or_nonlocal_host"
            return 400

    def signed_protocol_available(self):
        if not self.server.signed_protocol_enabled:
            self.error_reason = "signed_protocol_disabled"
            self.respond(404, {"error": "not found"})
            return False
        access_error = self.loopback_access(allow_adb_reverse=True)
        if access_error:
            self.respond(access_error, {"error": "local access required"})
            return False
        if self.server.original_config is None:
            self.error_reason = "protocol_key_pair_not_configured"
            self.respond(503, {"error": "original service not configured"})
            return False
        return True

    def prepare_starter_inventory(self, user_id, character_id):
        try:
            ready = service.prepare_starter_inventory(
                self.server.db, user_id, character_id, self.server.character_catalog,
                self.server.character_placeholder_defaults)
        except character_inventory.InventoryConflict:
            self.respond(409, {"error": "character inventory conflict"})
            return False
        except LookupError:
            self.respond(404, {"error": "character data unavailable"})
            return False
        if ready is None:
            self.error_reason = "starter_inventory_save_missing"
            self.respond(409, {"error": "save unavailable"})
            return False
        if not ready:
            self.error_reason = "starter_inventory_not_initialized"
            self.respond(503, {"error": "character catalog not configured"})
            return False
        return True

    def signed_protocol_post(self):
        lengths = self.headers.get_all("Content-Length", [])
        if not self.signed_protocol_available():
            return
        try:
            content_types = self.headers.get_all("Content-Type", [])
            if self.headers.get_all("Transfer-Encoding"):
                raise ValueError("Transfer-Encoding is not supported")
            if len(lengths) != 1:
                raise ValueError("exactly one Content-Length header is required")
            if not re.fullmatch(r"[0-9]{1,10}", lengths[0]) or int(lengths[0]) > MAX_BODY:
                raise ValueError("Content-Length must be a decimal integer no greater than 4096")
            if (len(content_types) != 1 or content_types[0].split(";", 1)[0].strip().lower()
                    != "application/x-www-form-urlencoded"):
                raise ValueError("Content-Type must be application/x-www-form-urlencoded")
            length = int(lengths[0])
            if len(self.request_body) != length:
                raise ValueError("request body length does not match Content-Length")
            config = self.server.original_config
            payload = wire_protocol.decode_signed_form(self.request_body, config[0], config[1])
            self.diagnostic_payload = payload
            if self.path == service.TOKEN_CREDENTIAL_PATH:
                if not all(isinstance(payload.get(name), str)
                           for name in ("verifier", "session_id", "user_id", "device_id")):
                    raise ValueError("invalid test session request")
                data = {"session_id": service.TEST_SESSION_ID}
            elif self.path == service.ROOT_FLAG_UPDATE_PATH:
                data = {}
            elif self.path == service.ASSET_UPDATE_PATH:
                data = {"val01": 0, "val02": 0}
            elif self.path == service.FINISH_ASSET_UPDATE_PATH:
                if (not all(isinstance(payload.get(name), str)
                            for name in ("session_id", "user_id", "device_id", "ver_code"))
                        or any(type(payload.get(name)) is not int
                               or not -(2 ** 31) <= payload[name] < 2 ** 31
                               for name in ("val00", "val01", "val02", "val03"))):
                    raise ValueError("session_id, user_id, device_id, ver_code must be strings; val00-val03 must be 32-bit integers")
                # 服务仅确认收到，原服务对更新状态的处理未知。
                data = None
            elif self.path == service.TUTORIAL_BATTLE_PATH:
                data = service.tutorial_battle(self.server.db, payload, self.server.character_catalog)
                if data is None:
                    self.error_reason = "pending_tutorial_character_missing"
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
            elif self.path == service.TUTORIAL_CHARACTER_PATH:
                data = service.tutorial_replay(payload, self.server.character_catalog,
                                              getattr(self.server, "tutorial_definitions", None))
            elif self.path == service.BATTLE_COMPO_PATH:
                character_id = service.tutorial_character(self.server.db, payload)
                if character_id is None:
                    self.error_reason = "pending_tutorial_character_missing"
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                if (any(type(payload.get(key)) is not int
                        or not -(2 ** 31) <= payload[key] < 2 ** 31
                        for key in ("help", "discovery"))
                        or type(payload.get("big_boss")) is not bool):
                    raise ValueError("help and discovery must be 32-bit integers; big_boss must be boolean")
                logging.warning("Battle composition uses synthetic local tutorial data")
                data = tutorial_fixture.build_tutorial_composition(character_id)
                if self.server.character_inventory_enabled:
                    if not self.prepare_starter_inventory(payload["user_id"], character_id):
                        return
                    try:
                        equipment = character_inventory.equip_data(
                            self.server.db, payload["user_id"], self.server.character_catalog)
                    except character_inventory.FormationUnavailable:
                        self.respond(409, {"error": "formation not initialized"})
                        return
                    except LookupError:
                        self.respond(409, {"error": "formation not initialized"})
                        return
                    if equipment is None:
                        self.error_reason = "equip_data_returned_none"
                        self.respond(409, {"error": "save unavailable"})
                        return
                    equip = equipment["equipData"]
                    selected = next((table["charaList"] for table in equip["tbl_list"]
                                     if table["tbl_id"] == equip["equip_tbl_id"]), None)
                    if (not selected or len(selected) > 5
                            or all(character["char_id"] == -1 for character in selected)):
                        self.error_reason = "selected_formation_empty_missing_or_over_five_slots"
                        self.respond(409, {"error": "tutorial formation unavailable"})
                        return
                    data["equip_array"] = selected + [{"char_id": -1} for _ in range(5 - len(selected))]
            elif self.path == service.USER_ITEM_PATH:
                data = service.saved_items(self.server.db, payload)
                if data is None:
                    self.error_reason = "saved_items_returned_none"
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path in (service.CHARACTER_COUNT_PATH, service.CHARACTER_STOCK_PATH,
                               service.CHARACTER_PAGE_PATH,
                               service.CHARACTER_MYPAGE_STOCK_PATH):
                user_id = service.parse_user_id(payload)
                character_id = database.supported_character(self.server.db, user_id)
                if character_id is None:
                    self.error_reason = "save_missing_or_tutorial_state_unsupported"
                    self.respond(409, {"error": "save unavailable"})
                    return
                if not self.server.character_inventory_enabled:
                    if self.path != service.CHARACTER_COUNT_PATH:
                        self.respond(503, {"error": "character inventory test not enabled"})
                        return
                    data = {"num": 1}
                else:
                    if not self.prepare_starter_inventory(user_id, character_id):
                        return
                    if self.path == service.CHARACTER_COUNT_PATH:
                        data = character_inventory.count(self.server.db, user_id)
                    elif self.path == service.CHARACTER_STOCK_PATH:
                        data = character_inventory.stock(self.server.db, user_id, self.server.character_catalog)
                    else:
                        data = character_inventory.mypage_stock(
                            self.server.db, user_id, self.server.character_catalog)
                    if data is None:
                        self.error_reason = "character_inventory_read_returned_none"
                        self.respond(409, {"error": "save unavailable"})
                        return
                    if self.path == service.CHARACTER_PAGE_PATH:
                        synthesis_rules = character_synthesis.load_rules()
                        data.update({
                            "synCamData": {"enableFlag": False, "rate": 1.0, "last_second": 0},
                            "awakeRaccoonDog": synthesis_rules["awakening_materials"],
                            "ryo_cost_rate": 1.0,
                            "ryo_lv_rate": synthesis_rules["powerup_level_cost_rate"],
                        })
            elif self.path in (service.CHARACTER_SYNTHESIS_PATH, service.CHARACTER_AWAKE_SYNTHESIS_PATH,
                               service.CHARACTER_GRACE_SYNTHESIS_PATH):
                user_id = service.parse_user_id(payload)
                if not self.server.character_inventory_enabled:
                    self.respond(503, {"error": "character inventory not enabled"})
                    return
                target, materials = character_synthesis_protocol.decode(payload)
                mode = {service.CHARACTER_SYNTHESIS_PATH: "level",
                        service.CHARACTER_AWAKE_SYNTHESIS_PATH: "awake",
                        service.CHARACTER_GRACE_SYNTHESIS_PATH: "grace"}[self.path]
                data = character_synthesis.synthesize(self.server.db, user_id, target, materials, mode)
            elif self.path in (service.CHARACTER_STATUS_PATH, service.CHARACTER_DESCRIPTION_PATH):
                user_id = service.parse_user_id(payload)
                character_id = database.supported_character(self.server.db, user_id)
                if character_id is None:
                    self.error_reason = "save_missing_or_tutorial_state_unsupported"
                    self.respond(409, {"error": "save unavailable"})
                    return
                if not self.server.character_inventory_enabled or not self.server.character_placeholder_defaults:
                    self.respond(503, {"error": "character detail simulation not enabled"})
                    return
                if not self.prepare_starter_inventory(user_id, character_id):
                    return
                stock = character_inventory.stock(self.server.db, user_id, self.server.character_catalog)
                if stock is None:
                    self.error_reason = "character_stock_returned_none"
                    self.respond(409, {"error": "save unavailable"})
                    return
                if user_id == getattr(self.server, "collection_override_user", None):
                    resources = getattr(self.server, "resource_catalog", None)
                    paths = () if resources is None else resources.files
                    stock = character_collection.detail_stock(
                        stock, self.server.character_catalog, paths, payload.get("em_id"))
                try:
                    if self.path == service.CHARACTER_STATUS_PATH:
                        data = character_detail_simulation.status(payload, {}, stock)
                    else:
                        data = character_detail_simulation.description(payload, {}, stock)
                except LookupError:
                    self.respond(404, {"error": "character detail unavailable"})
                    return
                logging.warning("Character details use synthetic test data")
            elif self.path in (service.CHARACTER_SETTING_GET_PATH, service.CHARACTER_SETTING_UPDATE_PATH):
                update = self.path == service.CHARACTER_SETTING_UPDATE_PATH
                args = service.character_setting_request(payload, self.server.character_catalog, update=update)
                user_id = args[0]
                if database.supported_character(self.server.db, user_id) is None:
                    self.error_reason = "save_missing_or_tutorial_state_unsupported"
                    self.respond(409, {"error": "save unavailable"})
                    return
                if not self.server.character_inventory_enabled:
                    self.respond(503, {"error": "character inventory test not enabled"})
                    return
                if update:
                    if not database.update_character_settings(self.server.db, *args):
                        self.error_reason = "starter_character_instance_unavailable"
                        self.respond(409, {"error": "starter character unavailable"})
                        return
                    data = None
                else:
                    row = database.read_character_settings(self.server.db, *args)
                    if row is None or not row[1] or not row[2]:
                        self.error_reason = "starter_character_instance_unavailable"
                        self.respond(409, {"error": "starter character unavailable"})
                        return
                    character_id, serial_no = args[1:]
                    is_restaurant = row[0] == character_id and serial_no == 0
                    data = {
                        "auto_sell": bool(row[4]), "auto_awake": bool(row[5]),
                        "is_high_resolution": bool(row[6]), "is_own": bool(row[3]),
                        "is_restaurant": is_restaurant,
                        "manpuku_rate": float(row[7]) if is_restaurant else 0.0,
                    }
            elif self.path == service.CHARACTER_COLLECTION_PATH:
                user_id = service.parse_user_id(payload)
                character_id = database.supported_character(self.server.db, user_id)
                if character_id is None:
                    self.error_reason = "save_missing_or_tutorial_state_unsupported"
                    self.respond(409, {"error": "save unavailable"})
                    return
                if not self.server.character_inventory_enabled:
                    self.respond(503, {"error": "character inventory test not enabled"})
                    return
                stock = character_inventory.stock(self.server.db, user_id, self.server.character_catalog)
                if stock is None:
                    self.error_reason = "character_stock_returned_none"
                    self.respond(409, {"error": "save unavailable"})
                    return
                data = character_collection.from_stock(stock, self.server.character_catalog)
            elif self.path in (service.GACHA_PARAM_PATH, service.FRIEND_GACHA_PATH):
                user_id = service.parse_user_id(payload)
                character_id = database.supported_character(self.server.db, user_id)
                if character_id is None:
                    self.error_reason = "save_missing_or_tutorial_state_unsupported"
                    self.respond(409, {"error": "save unavailable"})
                    return
                if not self.server.character_inventory_enabled or not self.server.character_placeholder_defaults:
                    self.respond(503, {"error": "local gacha test not enabled"})
                    return
                if self.path == service.FRIEND_GACHA_PATH:
                    expected = {"gacha_id": 1, "use_item": 0, "app_time": -1}
                    if (any(type(payload.get(key)) is not int or payload[key] != value
                            for key, value in expected.items())
                            or type(payload.get("num")) is not int
                            or payload["num"] not in (1, 10)
                            or ("local_request_id" in payload
                                and not isinstance(payload["local_request_id"], str))):
                        raise ValueError("invalid local gacha request")
                if not self.prepare_starter_inventory(user_id, character_id):
                    return
                if self.path == service.GACHA_PARAM_PATH:
                    data = gacha.parameters(self.server.db)
                else:
                    try:
                        characters = gacha.draw(
                            self.server.db, user_id, payload["num"], payload.get("local_request_id"),
                            catalog=getattr(self.server, "character_catalog", None))
                    except gacha.RequestConflict:
                        self.respond(409, {"error": "local request id conflict"})
                        return
                    except character_inventory.FormationUnavailable:
                        self.respond(409, {"error": "local gacha unavailable"})
                        return
                    except (LookupError, OverflowError):
                        self.respond(409, {"error": "local gacha unavailable"})
                        return
                    data = {"chara_array": characters, "first_flag": [0] * len(characters),
                            "getItemParam": None, "getItemNum": 0, "daruma_type": None,
                            "contents_array": None}
                logging.warning("Gacha uses synthetic test rules")
            elif self.path == service.EQUIP_SAVE_PATH:
                user_id = service.parse_user_id(payload)
                character_id = database.supported_character(self.server.db, user_id)
                if character_id is None:
                    self.error_reason = "save_missing_or_tutorial_state_unsupported"
                    self.respond(409, {"error": "save unavailable"})
                    return
                if not self.server.character_inventory_enabled:
                    self.respond(503, {"error": "character inventory test not enabled"})
                    return
                if not self.prepare_starter_inventory(user_id, character_id):
                    return
                selected, tables = character_formation_protocol.decode(payload)
                try:
                    saved = character_inventory.save_formation(
                        self.server.db, user_id, selected, tables)
                except LookupError:
                    self.respond(409, {"error": "formation unavailable"})
                    return
                if saved is None:
                    self.error_reason = "save_formation_returned_none"
                    self.respond(409, {"error": "save unavailable"})
                    return
                data = None
            elif self.path == service.ITEM_PARAM_PATH:
                try:
                    data = service.item_parameters(self.server.db, payload)
                except LookupError:
                    self.respond(404, {"error": "item data unavailable"})
                    return
                if data is None:
                    self.error_reason = "item_parameters_returned_none"
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path == service.LOGIN_BONUS_PATH:
                data = service.login_bonus(self.server.db, payload)
                if data is None:
                    self.error_reason = "login_bonus_returned_none"
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path == service.GIFT_PARAM_LIST_PATH:
                user_id = service.parse_user_id(payload)
                if database.supported_character(self.server.db, user_id) is None:
                    self.error_reason = "save_missing_or_tutorial_state_unsupported"
                    self.respond(409, {"error": "save unavailable"})
                    return
                # 本地暂未配置礼物，不推测原版发放规则。
                data = {
                    "allGiftList": [], "inviteGiftList": [], "mobaFriendGiftList": [],
                    "startPlayGiftList": [], "comebackGiftList": [], "preEntry": False,
                }
            elif self.path == service.SUPPORT_NOTICE_PATH:
                user_id = service.parse_user_id(payload)
                if database.supported_character(self.server.db, user_id) is None:
                    self.error_reason = "save_missing_or_tutorial_state_unsupported"
                    self.respond(409, {"error": "save unavailable"})
                    return
                # 本地暂未实现支援与友情点数。
                data = {"friendNum": 0, "wandererNum": 0, "getPoint": 0,
                        "nowPoint": 0, "gachaPoint": 0}
            elif self.path in (service.OPTION_GET_PATH, service.OPTION_SET_PATH,
                               service.REMOTE_GET_PATH, service.REMOTE_SET_PATH):
                user_id = service.parse_user_id(payload)
                if not database.save_exists(self.server.db, user_id):
                    self.error_reason = "save_missing"
                    self.respond(409, {"error": "save unavailable"})
                    return
                if self.path in (service.OPTION_GET_PATH, service.REMOTE_GET_PATH):
                    target = payload.get("get_user_id")
                    if type(target) is not int or not -(2 ** 31) <= target < 2 ** 31:
                        raise ValueError("get_user_id must be a 32-bit integer")
                    settings = preferences.get(self.server.db, user_id if target == -1 else str(target))
                    if settings is None:
                        self.error_reason = "requested_user_preferences_returned_none"
                        self.respond(404, {"error": "save unavailable"})
                        return
                    if self.path == service.OPTION_GET_PATH:
                        data = {"awake_picture": settings["awake_picture"]}
                    else:
                        data = {field: settings[field] for field in preferences.REMOTE_FIELDS}
                        # 客户端仅声明读取此字段，本地不提供对应设置。
                        data["rem_revo"] = 0
                else:
                    fields = (("awake_picture",) if self.path == service.OPTION_SET_PATH
                              else preferences.REMOTE_FIELDS)
                    if any(type(payload.get(field)) is not int
                           or not -(2 ** 31) <= payload[field] < 2 ** 31 for field in fields):
                        raise ValueError("option fields must be 32-bit integers")
                    if self.path == service.OPTION_SET_PATH:
                        preferences.set_picture(self.server.db, user_id, payload["awake_picture"])
                    else:
                        preferences.set_remote(self.server.db, user_id, payload)
                    data = None
            elif self.path == service.ADV_STOCK_HOME_PATH:
                user_id = service.parse_user_id(payload)
                if database.supported_character(self.server.db, user_id) is None:
                    self.error_reason = "save_missing_or_tutorial_state_unsupported"
                    self.respond(409, {"error": "save unavailable"})
                    return
                # 本地暂未配置主页待播放剧情；已播放记录不代表待播放库存。
                data = {"advPartIdList": []}
            elif self.path in (service.RESTAURANT_HOME_PATH, service.RESTAURANT_EXIT_PATH):
                user_id = service.parse_user_id(payload)
                if self.path == service.RESTAURANT_HOME_PATH:
                    data = restaurant.home(self.server.db, user_id,
                                           payload.get("is_realtime_countdown_end"))
                else:
                    data = restaurant.exit_restaurant(self.server.db, user_id)
                if data is None:
                    self.error_reason = "restaurant_home_or_exit_returned_none"
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path in (service.RESTAURANT_DETAIL_PATH, service.RESTAURANT_GIVE_PATH):
                user_id = service.parse_user_id(payload)
                if not self.server.restaurant_sample_rules:
                    self.respond(503, {"error": "restaurant test rules not enabled"})
                    return
                if self.path == service.RESTAURANT_DETAIL_PATH:
                    character_id = database.supported_character(self.server.db, user_id)
                    if character_id is None:
                        self.error_reason = "save_missing_or_tutorial_state_unsupported"
                        self.respond(409, {"error": "save unavailable"})
                        return
                    try:
                        characters = service.character_list(
                            {"chara_id_list": json.dumps([character_id])},
                            self.server.character_catalog, self.server.character_placeholder_defaults)
                    except LookupError:
                        self.respond(404, {"error": "character data unavailable"})
                        return
                    if characters is None:
                        self.respond(503, {"error": "character catalog not configured"})
                        return
                    catalog = {character_id: {"name": characters["nameList"][0],
                                              "model_id": characters["modelIdList"][0]}}
                    data = restaurant.details(self.server.db, user_id, catalog,
                                              allow_sample_defaults=True)
                else:
                    try:
                        data = restaurant.give(self.server.db, user_id, payload.get("osyokuji_type"),
                                               allow_sample_defaults=True)
                    except restaurant.InsufficientMoney:
                        self.respond(409, {"error": "insufficient restaurant money"})
                        return
                    except restaurant.InsufficientItems:
                        self.respond(409, {"error": "insufficient restaurant items"})
                        return
                    except restaurant.AlreadyFull:
                        self.respond(409, {"error": "restaurant already full"})
                        return
                if data is None:
                    self.error_reason = "restaurant_detail_or_give_returned_none"
                    self.respond(409, {"error": "save unavailable"})
                    return
                logging.warning("Restaurant uses synthetic test rules")
            elif self.path == service.MAIL_NUM_PATH:
                data = service.mail_count(self.server.db, payload)
                if data is None:
                    self.error_reason = "mail_count_returned_none"
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path in (service.MAIL_LIST_PATH, service.MAIL_OPEN_PATH,
                               service.MAIL_ALL_OPEN_PATH):
                user_id = service.parse_user_id(payload)
                try:
                    if self.path == service.MAIL_LIST_PATH:
                        data = mail.list_mail(self.server.db, user_id, payload.get("page"))
                    elif self.path == service.MAIL_OPEN_PATH:
                        data = mail.open_mail(self.server.db, user_id, payload.get("uid"))
                    else:
                        data = mail.open_all(self.server.db, user_id)
                except LookupError:
                    self.respond(404, {"error": "mail not found"})
                    return
                except OverflowError:
                    self.respond(409, {"error": "wallet limit exceeded"})
                    return
                if data is None:
                    self.error_reason = "mail_operation_returned_none"
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path in (service.MONEY_PATH, service.EVO_STOCK_PATH, service.EVO_SELL_PATH):
                user_id = service.parse_user_id(payload)
                if self.path == service.MONEY_PATH:
                    data = wallet.balance(self.server.db, user_id)
                elif self.path == service.EVO_STOCK_PATH:
                    data = evolution_inventory.stock(self.server.db, user_id)
                else:
                    try:
                        data = evolution_inventory.sell(
                            self.server.db, user_id, payload.get("evo_item_id"),
                            payload.get("evo_item_num"))
                    except LookupError:
                        self.respond(409, {"error": "insufficient evolution items"})
                        return
                    except OverflowError:
                        self.respond(409, {"error": "wallet limit exceeded"})
                        return
                if data is None:
                    self.error_reason = "wallet_or_evolution_operation_returned_none"
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path == service.MISSION_BATTLE_PATH:
                if not service.record_tutorial_mission_battle(self.server.db, payload):
                    self.error_reason = "pending_tutorial_missing_or_mission_result_conflict"
                    self.respond(409, {"error": "tutorial mission battle unavailable"})
                    return
                data = None
            elif self.path in (service.TUTORIAL_PROGRESS_UPDATE_PATH,
                               service.TUTORIAL_TOPICS_UPDATE_PATH):
                user_id = service.parse_user_id(payload)
                if self.path == service.TUTORIAL_PROGRESS_UPDATE_PATH:
                    progress = payload.get("progress")
                    if type(progress) is not int or not 0 <= progress <= service.TUTORIAL_CLEAR:
                        raise ValueError("progress must be an integer between 0 and TUTORIAL_CLEAR")
                    # 本地进度只能前进，完成后不可回退。
                    updated = database.update_tutorial_progress(self.server.db, user_id, progress)
                else:
                    topics = payload.get("saw_tutorial_topics")
                    if type(topics) is not int or not 0 <= topics < 2 ** 32:
                        raise ValueError("saw_tutorial_topics must be an unsigned 32-bit integer")
                    # 本地已读提示位只增不减。
                    updated = database.update_tutorial_topics(self.server.db, user_id, topics)
                if not updated:
                    self.error_reason = ("tutorial_progress_regressed_or_pending_state_missing"
                                         if self.path == service.TUTORIAL_PROGRESS_UPDATE_PATH
                                         else "tutorial_topics_save_missing")
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                data = None
            elif self.path == service.TUTORIAL_CLEAR_PATH:
                user_id = service.parse_user_id(payload)
                if not database.mark_tutorial_complete(self.server.db, user_id):
                    self.error_reason = "tutorial_save_or_pending_state_missing"
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                data = None
            elif self.path == service.USE_BP_PATH:
                user_id = service.parse_user_id(payload)
                try:
                    data = home_state.consume_tutorial_bp(
                        self.server.db, user_id, numeric_rules.load_commander_progression(),
                        numeric_rules.load_recovery_rules())
                except (LookupError, recovery.RecoveryConflict):
                    self.respond(409, {"error": "tutorial BP unavailable"})
                    return
                if data is None:
                    self.error_reason = "pending_tutorial_state_missing"
                    self.respond(409, {"error": "tutorial BP unavailable"})
                    return
            elif self.path == service.BIG_BOSS_RESULT_PATH:
                data = service.boss_result(self.server.db, payload)
                if data is None:
                    self.error_reason = "pending_tutorial_or_bp_receipt_missing_or_boss_result_conflict"
                    self.respond(409, {"error": "tutorial result unavailable"})
                    return
            elif self.path == service.CHARACTER_LIST_PATH:
                if service.supported_character(self.server.db, payload) is None:
                    self.error_reason = "save_missing_or_tutorial_state_unsupported"
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                try:
                    data = service.character_list(payload, self.server.character_catalog,
                                                  self.server.character_placeholder_defaults,
                                                  getattr(self.server, "story_characters", None))
                except KeyError as error:
                    self.error_reason = "character_catalog_response_field_missing"
                    if len(error.args) == 1 and error.args[0] in ("name", "model_id", "rarity"):
                        self.error_reason += "_" + error.args[0]
                    self.respond(404, {"error": "character data unavailable"})
                    return
                except LookupError:
                    self.error_reason = "requested_character_id_not_in_catalog"
                    self.respond(404, {"error": "character data unavailable"})
                    return
                if data is None:
                    self.error_reason = "character_catalog_not_configured"
                    self.respond(503, {"error": "character catalog not configured"})
                    return
            elif self.path == service.HOME_PARAM_PATH:
                user_id = service.parse_user_id(payload)
                if database.supported_character(self.server.db, user_id) is None:
                    self.error_reason = "save_missing_or_tutorial_state_unsupported"
                    self.respond(409, {"error": "save unavailable"})
                    return
                if not isinstance(payload.get("vc"), str):
                    raise ValueError("vc must be a string")
                try:
                    data = home_state.menu(self.server.db, user_id, numeric_rules.load_economy_rewards(),
                                           self.server.character_catalog)
                except character_inventory.FormationUnavailable:
                    self.respond(409, {"error": "home name, settings or formation unavailable"})
                    return
                except LookupError:
                    self.respond(409, {"error": "home name, settings or formation unavailable"})
                    return
                except ValueError:
                    self.respond(503, {"error": "invalid home menu configuration or stored state"})
                    return
                if data is None:
                    self.error_reason = "home_menu_returned_none"
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path in (service.ADV_PRESENT_LIST_PATH, service.ADV_PRESENT_CLAIM_PATH):
                if service.supported_character(self.server.db, payload) is None:
                    self.error_reason = "save_missing_or_tutorial_state_unsupported"
                    self.respond(409, {"error": "save unavailable"})
                    return
                if any(type(payload.get(key)) is not int
                       or not -(2 ** 31) <= payload[key] < 2 ** 31
                       for key in ("adv_part_id", "event_type")):
                    raise ValueError("adv_part_id and event_type must be 32-bit integers")
                story = (payload["adv_part_id"], payload["event_type"])
                configured = any(key[:2] == story for key in self.server.story_gift_catalog)
                if not configured and story not in ((1, 1), (1, 2)):
                    self.error_reason = "story_gift_mapping_missing"
                    self.respond(404, {"error": "not found"})
                    return
                if self.path == service.ADV_PRESENT_LIST_PATH:
                    try:
                        data = story_gifts.list_gifts(
                            self.server.db, payload["user_id"], *story, self.server.story_gift_catalog)
                    except story_gifts.ItemConflict:
                        self.respond(409, {"error": "conflicting story gift data"})
                        return
                else:
                    present = payload.get("presentParam")
                    if not isinstance(present, str):
                        raise ValueError("presentParam must be a JSON string")
                    try:
                        gift = json.loads(present)
                    except RecursionError:
                        raise ValueError("presentParam JSON nesting is too deep") from None
                    if not isinstance(gift, dict) or type(gift.get("id")) is not int:
                        raise ValueError("presentParam must contain an integer id")
                    try:
                        data = story_gifts.claim(
                            self.server.db, payload["user_id"], *story, gift["id"],
                            self.server.story_gift_catalog)
                    except LookupError:
                        self.respond(404, {"error": "story gift unavailable"})
                        return
                    except OverflowError:
                        self.respond(409, {"error": "evolution item limit exceeded"})
                        return
                    except story_gifts.ItemConflict:
                        self.respond(409, {"error": "conflicting evolution item data"})
                        return
                if data is None:
                    self.error_reason = "story_gift_operation_returned_none"
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path == service.ADV_PLAY_FLAG_PATH:
                if any(type(payload.get(key)) is not int
                       or not -(2 ** 31) <= payload[key] < 2 ** 31
                       for key in ("adv_part_id", "event_type")):
                    raise ValueError("adv_part_id and event_type must be 32-bit integers")
                logging.info("Story play flag: adv_part_id=%d event_type=%d",
                             payload["adv_part_id"], payload["event_type"])
                user_id = service.parse_user_id(payload)
                if not database.save_exists(self.server.db, user_id):
                    self.error_reason = "story_play_save_missing"
                    self.respond(409, {"error": "save unavailable"})
                    return
                selection = database.starter_selection(self.server.db, user_id)
                tutorials = getattr(self.server, "tutorial_definitions", None)
                if selection is None:
                    raise LookupError("persisted tutorial starter selection unavailable")
                tutorial_catalog.character(tutorials, selection)
                if payload["event_type"] not in (0, 1, 2, 3):
                    self.error_reason = "story_event_type_not_supported"
                    self.respond(404, {"error": "not found"})
                    return
                if not any(story["adv_part_id"] == payload["adv_part_id"]
                           for story in tutorials[selection]["stories"]):
                    self.error_reason = "story_adv_part_mapping_missing"
                    self.respond(404, {"error": "not found"})
                    return
                if not service.record_tutorial_story_played(self.server.db, payload):
                    self.error_reason = "story_play_save_missing_or_tutorial_state_unsupported"
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                data = None
            elif self.path in (service.MY_PAGE_PATH, service.MY_FRIENDS_PATH,
                               service.EQUIP_DATA_PATH, service.CHARA_BOOST_PATH,
                               service.CHARA_LEVEL_PATH, service.ADV_PART_PATH):
                character_id = service.supported_character(self.server.db, payload)
                if character_id is None:
                    self.error_reason = "save_missing_or_tutorial_state_unsupported"
                    if self.path == service.MY_PAGE_PATH:
                        self.error_reason = ("save_missing" if not database.save_exists(
                            self.server.db, payload["user_id"]) else "tutorial_state_unsupported")
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                if self.path == service.MY_PAGE_PATH:
                    try:
                        data = home_state.mypage(
                            self.server.db, payload["user_id"],
                            numeric_rules.load_commander_progression(),
                            numeric_rules.load_recovery_rules(),
                            catalog=getattr(self.server, "character_catalog", None))
                    except (LookupError, recovery.RecoveryConflict):
                        self.respond(409, {"error": "persisted home state unavailable"})
                        return
                    except OverflowError:
                        self.respond(409, {"error": "home state exceeds client range"})
                        return
                    except ValueError:
                        self.respond(503, {"error": "invalid home configuration or stored state"})
                        return
                    if data is None:
                        self.error_reason = "save_unavailable"
                        self.respond(409, {"error": "save unavailable"})
                        return
                elif self.path == service.MY_FRIENDS_PATH:
                    data = {"userName": "Local test", "friendList": []}
                elif self.path == service.EQUIP_DATA_PATH:
                    if self.server.character_inventory_enabled:
                        if not self.prepare_starter_inventory(payload["user_id"], character_id):
                            return
                        try:
                            data = character_inventory.equip_data(
                                self.server.db, payload["user_id"], self.server.character_catalog)
                        except character_inventory.FormationUnavailable:
                            self.respond(409, {"error": "formation not initialized"})
                            return
                        except LookupError:
                            self.respond(409, {"error": "formation not initialized"})
                            return
                    else:
                        data = tutorial_fixture.build_tutorial_equip(character_id)
                elif self.path == service.CHARA_BOOST_PATH:
                    data = {"boost_list": []}
                elif self.path == service.CHARA_LEVEL_PATH:
                    data = character_synthesis.level_data(self.server.character_catalog)
                else:
                    data = service.tutorial_story(
                        self.server.db, payload, getattr(self.server, "tutorial_definitions", None))
            elif self.path == service.SAVE_INITIALIZE_PATH:
                user_id = payload.get("user_id")
                if (not isinstance(user_id, str) or not user_id
                        or len(user_id.encode("utf-8")) > 256
                        or not isinstance(payload.get("device_id"), str)
                        or not payload["device_id"]):
                    raise ValueError("user_id and device_id must be nonempty strings; user_id is limited to 256 UTF-8 bytes")
                if not database.tutorial_pending(self.server.db, user_id):
                    self.error_reason = "pending_tutorial_state_missing"
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                data = None
            elif self.path in (service.TUTORIAL_PROGRESS_PATH,
                               service.UPDATE_DISPLAY_NAME_PATH,
                               service.ACCOUNT_DELETE_CHECK_PATH,
                               service.TITLE_PARAM_PATH):
                if not all(isinstance(payload.get(name), str)
                           for name in ("session_id", "user_id", "device_id")):
                    raise ValueError("session_id, user_id and device_id must be strings")
                if self.path == service.TUTORIAL_PROGRESS_PATH:
                    progress = database.tutorial_progress(self.server.db, payload["user_id"])
                    data = {"progress": progress, "new_tutorial": False}
                elif self.path == service.ACCOUNT_DELETE_CHECK_PATH:
                    data = {"isAccountDelete": False}
                elif self.path == service.TITLE_PARAM_PATH:
                    if not isinstance(payload.get("vc"), str):
                        raise ValueError("vc must be a string")
                    save = service.save_request(
                        self.server.db, service.SAVE_CHECK_PATH, payload)
                    pending = database.tutorial_pending(self.server.db, payload["user_id"])
                    completed = database.is_tutorial_complete(self.server.db, payload["user_id"])
                    if save["result"] and not pending and not completed:
                        self.error_reason = "save_exists_without_pending_or_completed_tutorial"
                        self.respond(503, {"error": "existing save state unsupported"})
                        return
                    if completed:
                        title_route = service.TITLE_OPEN_HOME
                    elif pending:
                        title_route = service.TITLE_RESUME_TUTORIAL
                    else:
                        title_route = service.TITLE_FIRST_PLAY
                    data = {"br": title_route, "title_bg_name": ""}
                else:
                    try:
                        configured_name = numeric_rules.load_home_menu()["initial_display_name"]
                        updated = home_state.initialize_display_name(
                            self.server.db, payload["user_id"], configured_name)
                    except home_state.HomeUnavailable:
                        self.respond(409, {"error": "home settings unavailable"})
                        return
                    except ValueError:
                        self.respond(503, {"error": "invalid home menu configuration"})
                        return
                    if not updated:
                        self.error_reason = "save_missing"
                        self.respond(409, {"error": "save unavailable"})
                        return
                    data = None
            else:
                data = service.save_request(
                    self.server.db, self.path, payload, self.server.character_catalog,
                    getattr(self.server, "tutorial_definitions", None))
            self.original_response(service.response(config, data))
        except character_inventory.InventoryConflict:
            self.respond(409, {"error": "character inventory conflict"})
        except character_inventory.FormationUnavailable:
            self.respond(409, {"error": "character inventory unavailable"})
        except tutorial_catalog.StoryUnavailable:
            self.respond(503, {"error": "tutorial story mapping unavailable"})
        except LookupError:
            self.respond(503, {"error": "character or tutorial definition unavailable"})
        except (ValueError, UnicodeError, OverflowError):
            self.respond(400, {"error": "invalid request"})
        except sqlite3.Error:
            self.respond(500, {"error": "service unavailable"})

    def do_GET(self):
        news_response = news.route("GET", self.path)
        if news_response is not None:
            self.request_handler = "news"
            if not self.server.signed_protocol_enabled:
                self.error_reason = "news_route_disabled"
                self.respond(404, {"error": "not found"})
                return
            access_error = self.loopback_access(allow_adb_reverse=True)
            if access_error:
                self.respond(access_error, {"error": "local access required"})
                return
            self.send_response(news_response.status)
            for name, value in news_response.headers:
                self.send_header(name, value)
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(news_response.body)
            self.close_connection = True
        elif self.path == service.VERSION_PATH:
            self.request_handler = "version"
            if self.server.original_config is None:
                self.error_reason = "protocol_key_pair_not_configured"
                self.respond(503, {"error": "original service not configured"})
                return
            self.original_response(service.version_response(self.server.original_config))
        elif self.path == service.TEMPORARY_CREDENTIAL_PATH:
            self.request_handler = "signed_protocol"
            if self.signed_protocol_available():
                self.original_response(service.response(
                    self.server.original_config,
                    {"session_id": service.TEST_SESSION_ID, "oauth_token": ""}
                ))
        else:
            self.error_reason = "get_route_not_implemented"
            self.respond(404, {"error": "not found"})

    def original_response(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def do_PUT(self):
        self.receive_body()
        self.error_reason = "put_route_not_implemented"
        self.respond(404, {"error": "not found"})

    def do_OPTIONS(self):
        self.request_handler = "cors"
        self.error_reason = "cross_origin_requests_not_enabled"
        self.respond(403, {"error": "origin not allowed"})

    def do_DELETE(self):
        self.receive_body()
        self.error_reason = "delete_route_not_implemented"
        self.respond(404, {"error": "not found"})
