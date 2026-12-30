"""HTTP request handling, authentication, and response envelopes."""

import base64
import ipaddress
import json
import logging
import re
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from client import mobage_sdk, service, signed_dispatch, wire_protocol
from client.signed_result import RESPONDED
from database.core import StorageError
from game import character_inventory, home_state, recovery, server_clock, tutorial_catalog
from web import news


_SOURCE = Path(__file__).resolve().parents[1]
_DIAGNOSTIC_DIRS = {_SOURCE / name for name in ("game", "client", "web")}
MAX_BODY = 4096
_logged_errors = threading.local()


def error_diagnostic(error, tb):
    """Only log messages known to be literal or explicitly constructed from numeric IDs."""
    message = str(error)
    last = tb
    while last and last.tb_next:
        last = last.tb_next
    local = (last is not None
             and Path(last.tb_frame.f_code.co_filename).resolve().parent in _DIAGNOSTIC_DIRS)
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
        local = Path(frame.filename).resolve().parent in _DIAGNOSTIC_DIRS
        frames.append({"file": Path(frame.filename).name if local else "<external>",
                       "line": frame.lineno, "function": frame.name if local else "<external>"})
    return {"type": type(error).__name__, "message": message, "frames": frames}


def sdk_post(handler):
    if not handler.server.signed_protocol_enabled:
        return handler.respond(404, {"error": "not found"})
    denied = handler.game_access()
    if denied:
        return handler.respond(denied, {"error": "access denied"})
    try:
        body = handler.request_body
        if (not body or len(body) != int(handler.headers["Content-Length"])
                or len(handler.headers.get_all("Content-Type", [])) != 1
                or handler.headers.get_content_type() != "application/json"):
            raise ValueError("invalid request")
        data = json.loads(body.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("invalid envelope")
        result = mobage_sdk.dispatch(handler.server.db, data)
    except (ValueError, RecursionError):
        return handler.respond(400, {"error": "invalid request"})
    except StorageError:
        return handler.respond(503, {"error": "service unavailable"})
    if result is None:
        return handler.respond(404, {"error": "unknown SDK method"})
    return handler.respond(200, result)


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
                # A request that exceeded the drain timeout may finish after close.
                if not diagnostic.closed:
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
        details = {"path": path, "handler": getattr(self, "request_handler", "unmatched"),
                   "status": status}
        if known_resource and details["handler"] == "unmatched":
            details["handler"] = "resource"
        caller = sys._getframe(2)
        if Path(caller.f_code.co_filename).resolve().parent in _DIAGNOSTIC_DIRS:
            details["caller"] = {"file": Path(caller.f_code.co_filename).name,
                                 "line": caller.f_lineno, "function": caller.f_code.co_name}
        if getattr(self, "error_reason", None):
            details["reason_code"] = self.error_reason
        if isinstance(payload, dict) and isinstance(payload.get("error"), str):
            details["reason"] = payload["error"]
        if error is not None:
            details["exception"] = error_diagnostic(error, error.__traceback__)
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
        if self.path == mobage_sdk.PATH:
            self.request_handler = "mobage_sdk"
            return sdk_post(self)
        if self.path in service.IMPLEMENTED_POST_PATHS:
            self.request_handler = "signed_protocol"
            self.signed_protocol_post()
            return
        self.error_reason = "post_route_not_implemented"
        self.respond(404, {"error": "not found"})

    def game_access(self):
        if self.headers.get_all("Origin"):
            self.error_reason = "origin_header_not_allowed"
            return 403
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1:
            self.error_reason = "host_header_count_must_equal_one"
            return 400
        policy = self.server.game_endpoint
        if not any(ipaddress.IPv4Address(self.client_address[0]) in net for net in policy.networks):
            self.error_reason = "game_network_not_allowed"
            return 403
        if not policy.accepts(self.client_address[0], hosts[0]):
            self.error_reason = "game_host_not_allowed"
            return 400
        return None

    def signed_protocol_available(self):
        if not self.server.signed_protocol_enabled:
            self.error_reason = "signed_protocol_disabled"
            self.respond(404, {"error": "not found"})
            return False
        access_error = self.game_access()
        if access_error:
            self.respond(access_error, {"error": "access denied"})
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
            payload = wire_protocol.decode_signed_form(
                self.request_body, config[0], config[1], stamina=self.path == service.USE_STAMINA_PATH)
            self.diagnostic_payload = payload
            data = signed_dispatch.dispatch(self, payload)
            if data is RESPONDED:
                return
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
        except StorageError:
            self.respond(500, {"error": "service unavailable"})

    def do_GET(self):
        if self.path.partition("?")[0] == "/favicon.ico":
            self.request_handler = "favicon"
            self.send_response(204)
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            return
        from web.news import activities, draws
        news_response = news.route("GET", self.path)
        page = self.path.partition("?")[0]
        if news_response is not None or page in activities.PAGES or page in draws.PAGES:
            self.request_handler = "news"
            if not self.server.signed_protocol_enabled:
                self.error_reason = "news_route_disabled"
                self.respond(404, {"error": "not found"})
                return
            access_error = self.game_access()
            if access_error:
                self.respond(access_error, {"error": "access denied"})
                return
            if news_response is None:
                try:
                    if page in draws.PAGES:
                        news_response = draws.render(page, self.server.db, self.server.character_catalog)
                    else:
                        news_response = activities.render(page, self.server.db)
                except (LookupError, StorageError):
                    self.error_reason = "activity_page_unavailable"
                    self.respond(503, {"error": "activity page unavailable"})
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
            denied = self.game_access()
            if denied:
                return self.respond(denied, {"error": "access denied"})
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
