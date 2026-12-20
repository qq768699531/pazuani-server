"""Same-port management routes for a trusted local network."""

import ipaddress
import json
import logging
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from database import admin_definitions as admin_database
from . import preview as admin_preview
from . import atlas, resources, stories
from . import friends
from database import admin_items as items
from database import admin_player as player_database
from database import admin_inventory as inventory_database
from database import admin_tutorial as tutorial_database
import database.gacha
import gacha
import mail
import service
from server_address import PRIVATE_NETWORKS as _PRIVATE, lan_address


_DIST = Path(__file__).with_name("dist")
_ASSET = re.compile(r"/admin/assets/([A-Za-z0-9_-]+-[A-Za-z0-9_-]+\.(js|css))\Z")
_DETAIL = re.compile(r"/admin/api/characters/([0-9]{1,10})\Z")
_STAR_DETAIL = re.compile(r"/admin/api/stars/([0-9]{1,10})\Z")
_PREVIEW = re.compile(r"/admin/api/characters/([0-9]{1,10})/(portrait|avatar)\Z")
_SPECIAL_ICON = re.compile(r"/admin/api/special-types/([0-9]{1,2})/icon\Z")
_ATTRIBUTE_ICON = re.compile(r"/admin/api/attribute-icons/([0-9]{1,2})\Z")
_MAX_BODY = 32768
_ABILITY_ROUTES = {
    f"/admin/api/{kind}{suffix}": (kind, action)
    for kind in ("skill", "special")
    for suffix, action in (("s", "record"), ("-effect", "effect"), ("-copy", "copy"), ("-delete", "delete"))
}


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("non-finite JSON value")


def _character_page(self, parsed):
    query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
    intervals = ("id", "collection_no")
    allowed = {"search", "page", "focus", "page_size", "sort", "desc", "attribute", "star_level"}
    if (set(query) - allowed - atlas.range_fields(*intervals) or any(len(values) != 1 for values in query.values())
            or not re.fullmatch(r"[0-9]{1,10}", query.get("page", ["1"])[0])):
        raise ValueError("invalid query")
    size = atlas.page_size(query, admin_database.CHARACTER_PAGE_SIZE)
    page = int(query.get("page", ["1"])[0])
    search = query.get("search", [""])[0]
    with self.server.admin_lock:
        excluded = atlas.excluded(self.server)
        options = atlas.list_options(query, intervals=intervals, attribute=(0, 4), star_level=(1, 7))
        if "focus" in query:
            if search or options:
                raise ValueError("定位武将时不能同时搜索、筛选或排序")
            ids = sorted(self.server.character_catalog.keys() - set(excluded))
            page = atlas.focus_page(ids, query["focus"][0], size)
        result = admin_database.list_characters(self.server.db, search, page, excluded, size, **options)
    return result


def _serve_gacha(self, parsed):
    query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
    if query and (set(query) != {"kind"} or len(query["kind"]) != 1):
        raise ValueError("无效的卡池查询")
    kind = query.get("kind", ["friend"])[0]
    if parsed.path == "/admin/api/gacha-config":
        with self.server.admin_lock:
            eligible = set(gacha.eligible_ids(gacha.draw_catalog(self.server), kind))
            result = player_database.gacha_config(self.server.db, kind, eligible=eligible)
        self.respond(200, result)
        return
    with self.server.admin_lock:
        catalog = gacha.draw_catalog(self.server)
        result = database.gacha.pools_for(self.server.db, kind)
        result["characters"] = [
            {"id": key, "name": catalog[key]["param"]["em_name"], "star": catalog[key]["star_level"]}
            for key in sorted(gacha.eligible_ids(catalog, kind))]
    self.respond(200, result)
    return


def _validate_initial_model(self, payload):
    if isinstance(payload["changes"], dict) and "model_id" in payload["changes"]:
        models = getattr(self.server.resource_catalog, "complete_models", None)
        value = str(payload["changes"]["model_id"])
        if re.fullmatch(r"[0-9]{1,10}", value) and int(value) >= atlas.COSTUME_OFFSET:
            raise ValueError("换装资源不能作为基础模型")
        if models is not None and (not re.fullmatch(r"[0-9]{1,10}", value) or int(value) not in models):
            raise ValueError("武将需要完整立绘和头像")


def _validate_base_models(*models):
    if any(type(model) is int and model >= atlas.COSTUME_OFFSET for model in models):
        raise ValueError("换装资源不能作为独立武将")


class AdminHandler:
    def _local_interface_allowed(self):
        if not self.server.admin_lan_host:
            return True
        local = self.connection.getsockname()[0]
        return local in ("127.0.0.1", self.server.admin_lan_host)

    def _admin_access(self, write=False):
        if not self._local_interface_allowed():
            return False
        try:
            client = ipaddress.IPv4Address(self.client_address[0])
        except ipaddress.AddressValueError:
            return False
        local_client = client.is_loopback
        if not local_client and (not self.server.admin_lan_host
                                 or not any(client in network for network in _PRIVATE)):
            return False
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1:
            return False
        host = hosts[0].lower()
        port = self.server.server_address[1]
        allowed = {f"{self.server.admin_lan_host}:{port}"} if self.server.admin_lan_host else set()
        if local_client:
            allowed.update((f"127.0.0.1:{port}", f"localhost:{port}"))
        if host not in allowed:
            return False
        origins = self.headers.get_all("Origin", [])
        if write and (len(origins) != 1 or origins[0].lower() != f"http://{host}"):
            return False
        if not write and origins and (len(origins) != 1 or origins[0].lower() != f"http://{host}"):
            return False
        fetch_sites = self.headers.get_all("Sec-Fetch-Site", [])
        return len(fetch_sites) <= 1 and (not fetch_sites or fetch_sites[0].lower() in ("same-origin", "none"))

    def log_request(self, code="-", size="-"):
        if getattr(self, "path", "").partition("?")[0].startswith("/admin"):
            logging.info("HTTP method=%s path=/admin status=%s handler=admin",
                         getattr(self, "command", "-"), code)
            return
        super().log_request(code, size)

    def _admin_send(self, data, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self'; "
                         "style-src 'self'; script-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True

    def _admin_failure(self, error):
        if isinstance(error, admin_preview.PreviewError):
            self.respond(404, {"error": "preview unavailable", "reason_code": error.code})
        elif isinstance(error, LookupError):
            self.respond(404, {"error": str(error)})
        elif isinstance(error, UnicodeError):
            self.respond(400, {"error": "request must be valid UTF-8"})
        elif isinstance(error, (ValueError, OverflowError, json.JSONDecodeError)):
            self.respond(400, {"error": str(error)})
        else:
            logging.error("Admin operation failed: %s", type(error).__name__)
            self.respond(500, {"error": "administration operation failed"})

    def do_GET(self):
        if not self._local_interface_allowed():
            self.respond(403, {"error": "interface not allowed"})
            return
        parsed = urlsplit(self.path)
        if not (parsed.path == "/admin" or parsed.path.startswith("/admin/")):
            if (self.server.admin_lan_host and parsed.path == service.VERSION_PATH
                    and not ipaddress.ip_address(self.client_address[0]).is_loopback):
                self.respond(403, {"error": "local access required"})
                return
            return super().do_GET()
        self.request_handler = "admin"
        if not self._admin_access():
            self.respond(403, {"error": "administration origin or host not allowed"})
            return
        try:
            if parsed.path == "/admin":
                if parsed.query:
                    raise ValueError("query not allowed")
                self.send_response(303)
                self.send_header("Location", "/admin/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            asset = _ASSET.fullmatch(parsed.path)
            notice = parsed.path == "/admin/THIRD_PARTY_NOTICES.txt"
            if parsed.path == "/admin/" or asset or notice:
                if parsed.query:
                    raise ValueError("query not allowed")
                path = (_DIST / "THIRD_PARTY_NOTICES.txt" if notice else
                        _DIST / "index.html" if asset is None else _DIST / "assets" / asset[1])
                content_type = ("text/plain; charset=utf-8" if notice else "text/html; charset=utf-8" if asset is None else
                                "text/javascript; charset=utf-8" if asset[2] == "js" else "text/css; charset=utf-8")
                if not path.is_file():
                    raise LookupError("administration frontend asset not found")
                self._admin_send(path.read_bytes(), content_type)
                return
            if parsed.path == "/admin/api/stories":
                if parsed.query:
                    raise ValueError("invalid query")
                with self.server.admin_lock:
                    result = stories.view(self.server)
                self.respond(200, result)
                return
            if parsed.path == "/admin/api/atlas":
                with self.server.admin_lock:
                    result = atlas.view(self.server, parsed.query)
                self.respond(200, result)
                return
            if parsed.path == "/admin/api/characters":
                result = _character_page(self, parsed)
                self.respond(200, result)
                return
            if parsed.path == "/admin/api/items":
                if parsed.query:
                    raise ValueError("query not allowed")
                self.respond(200, items.catalog(self.server.db))
                return
            if parsed.path == "/admin/api/friends":
                query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
                if set(query) != {"id"} or len(query["id"]) != 1:
                    raise ValueError("invalid query")
                self.respond(200, friends.detail(self.server.db, query["id"][0]))
                return
            if parsed.path == "/admin/api/players":
                query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
                allowed = {"search", "page", "page_size", "sort", "desc", "character_id"}
                if (set(query) - allowed - atlas.range_fields("character_id") or any(len(values) != 1 for values in query.values())
                        or not re.fullmatch(r"[0-9]{1,10}", query.get("page", ["1"])[0])):
                    raise ValueError("invalid query")
                self.respond(200, admin_database.list_players(
                    self.server.db, query.get("search", [""])[0], int(query.get("page", ["1"])[0]),
                    atlas.page_size(query, admin_database.PAGE_SIZE),
                    **atlas.list_options(query, intervals=("character_id",), character_id=(0, 2147483647))))
                return
            if parsed.path == "/admin/api/player":
                query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
                if set(query) != {"id"} or len(query["id"]) != 1:
                    raise ValueError("invalid query")
                self.respond(200, admin_database.player_detail(self.server.db, query["id"][0]))
                return
            if parsed.path == "/admin/api/player-state":
                query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
                if set(query) != {"id"} or len(query["id"]) != 1:
                    raise ValueError("invalid query")
                self.respond(200, player_database.player_state(self.server.db, query["id"][0]))
                return
            if parsed.path in ("/admin/api/gacha-pools", "/admin/api/gacha-config"):
                return _serve_gacha(self, parsed)
            if parsed.path in {"/admin/api/player-instances", "/admin/api/player-formation",
                               "/admin/api/player-tutorial"}:
                query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
                allowed = {"id", "page"} if parsed.path.endswith("instances") else {"id"}
                if (not {"id"} <= set(query) <= allowed or any(len(values) != 1 for values in query.values())
                        or not re.fullmatch(r"[0-9]{1,10}", query.get("page", ["1"])[0])):
                    raise ValueError("invalid player query")
                if parsed.path.endswith("instances"):
                    result = inventory_database.instances(self.server.db, query["id"][0], int(query.get("page", ["1"])[0]))
                elif parsed.path.endswith("formation"):
                    result = inventory_database.formation(self.server.db, query["id"][0])
                else:
                    result = tutorial_database.tutorial(self.server.db, query["id"][0])
                self.respond(200, result)
                return
            if parsed.path == "/admin/api/resources":
                self.respond(200, resources.choices(self.server.db, self.server.preview_catalog, parsed.query))
                return
            if parsed.path in ("/admin/api/skills", "/admin/api/specials"):
                if parsed.query:
                    raise ValueError("query not allowed")
                self.respond(200, admin_database.skill_library(self.server.db, _ABILITY_ROUTES[parsed.path][0]))
                return
            if parsed.path == "/admin/api/stars":
                if not parsed.query:
                    self.respond(200, {"stars": admin_database.stars()})
                    return
                query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
                if (set(query) - {"search", "page"} or any(len(values) != 1 for values in query.values())
                        or not re.fullmatch(r"[0-9]{1,10}", query.get("page", ["1"])[0])):
                    raise ValueError("invalid query")
                self.respond(200, admin_database.list_stars(
                    query.get("search", [""])[0], int(query.get("page", ["1"])[0])))
                return
            match = _ATTRIBUTE_ICON.fullmatch(parsed.path)
            if match:
                if parsed.query:
                    raise ValueError("query not allowed")
                with self.server.preview_lock:
                    data = admin_preview.attribute_icon(self.server.preview_atlas_root, int(match[1]))
                self._admin_send(data, "image/png")
                return
            match = _SPECIAL_ICON.fullmatch(parsed.path)
            if match:
                query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
                if (set(query) != {"attribute"} or len(query["attribute"]) != 1
                        or not re.fullmatch(r"-?[0-9]{1,10}", query["attribute"][0])):
                    raise ValueError("invalid character attribute")
                with self.server.preview_lock:
                    data = admin_preview.special_icon(self.server.preview_atlas_root, int(match[1]),
                                                      int(query["attribute"][0]))
                self._admin_send(data, "image/png")
                return
            if parsed.query:
                raise ValueError("query not allowed")
            match = re.fullmatch(r"/admin/api/resources/model/([1-9][0-9]{0,9})/(portrait|avatar)", parsed.path)
            if match and int(match[1]) < 2 ** 31:
                with self.server.preview_lock:
                    data = admin_preview.character_image(self.server.preview_catalog, {"model_id": int(match[1])},
                                                         match[2], self.server.preview_metadata)
                self._admin_send(data, "image/png")
                return
            match = _STAR_DETAIL.fullmatch(parsed.path)
            if match:
                self.respond(200, admin_database.star_definition(int(match[1])))
                return
            match = _DETAIL.fullmatch(parsed.path)
            if match:
                key = int(match[1])
                row = self.server.character_catalog.get(key, {})
                if atlas.is_costume(key, row):
                    raise LookupError("换装资源请从对应武将查看")
                detail = admin_database.character_detail(self.server.db, key)
                detail["costume_model_id"] = row.get("costume_model_id")
                self.respond(200, detail)
                return
            match = _PREVIEW.fullmatch(parsed.path)
            if match:
                character = self.server.character_catalog.get(int(match[1]))
                if character is None:
                    raise LookupError("character not found")
                with self.server.preview_lock:
                    data = admin_preview.character_image(self.server.preview_catalog, character, match[2],
                                                          self.server.preview_metadata)
                self._admin_send(data, "image/png")
                return
            raise LookupError("administration route not found")
        except (ValueError, LookupError, OSError, sqlite3.Error) as error:
            self._admin_failure(error)

    def do_POST(self):
        if not self._local_interface_allowed():
            self.respond(403, {"error": "interface not allowed"})
            return
        if not self.path.startswith("/admin/"):
            return super().do_POST()
        self.request_handler = "admin"
        if not self._admin_access(write=True):
            self.respond(403, {"error": "administration origin or host not allowed"})
            return
        try:
            if self.path not in {"/admin/api/characters", "/admin/api/player",
                                 "/admin/api/items", "/admin/api/friends", "/admin/api/stories",
                                 *_ABILITY_ROUTES, "/admin/api/mail",
                                 "/admin/api/mail-draft", "/admin/api/player-section",
                                 "/admin/api/mail-edit", "/admin/api/gacha-config", "/admin/api/gacha-pools",
                                 "/admin/api/player-instance",
                                 "/admin/api/player-formation", "/admin/api/player-tutorial",
                                 "/admin/api/character-statistics", "/admin/api/character-initial-values",
                                 "/admin/api/skill-presets", "/admin/api/skill-type", "/admin/api/skill-level",
                                 "/admin/api/character-copy", "/admin/api/character-delete", "/admin/api/character-create"}:
                raise LookupError("administration route not found")
            limit = 2**21 if self.path in ("/admin/api/gacha-pools", "/admin/api/stories") else _MAX_BODY
            lengths, types = self.headers.get_all("Content-Length", []), self.headers.get_all("Content-Type", [])
            if (self.headers.get_all("Transfer-Encoding") or len(lengths) != 1
                    or not re.fullmatch(r"[0-9]{1,7}", lengths[0])
                    or int(lengths[0]) > limit
                    or len(types) != 1 or types[0].strip().lower() != "application/json"):
                raise ValueError("expected bounded application/json request")
            data = self.rfile.read(int(lengths[0]))
            if len(data) != int(lengths[0]):
                raise ValueError("incomplete request body")
            try:
                payload = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_pairs,
                                     parse_constant=_reject_constant)
            except RecursionError:
                raise ValueError("JSON nesting is too deep") from None
            if not isinstance(payload, dict):
                raise ValueError("invalid request fields")
            kind, action = _ABILITY_ROUTES.get(self.path, (None, None))
            if kind and payload.get("kind") != kind:
                raise ValueError("record type does not match route")
            if self.path == "/admin/api/stories" and set(payload) == {"event", "expected", "stages", "actors", "dialogue"}:
                with self.server.admin_lock:
                    result = stories.save(self.server, **payload)
            elif self.path == "/admin/api/items" and set(payload) == {"item_id", "values", "expected"}:
                result = items.save(self.server.db, **payload)
            elif self.path == "/admin/api/friends" and set(payload) == {"user_id", "target", "action", "expected"}:
                result = friends.change(self.server.db, **payload)
            elif self.path == "/admin/api/characters" and set(payload) == {"changes"}:
                changes = payload["changes"]
                if not isinstance(changes, list) or len(changes) != 1:
                    raise ValueError("expected one character change")
                change = changes[0]
                if (not isinstance(change, dict) or not isinstance(change.get("expected"), str)
                        or not re.fullmatch(r"[0-9a-f]{64}", change["expected"])):
                    raise ValueError("character revision required")
                with self.server.admin_lock:
                    catalog, revisions = admin_database.update_characters(self.server.db, changes)
                    atlas.publish(self.server, catalog)
                result = {"updated": len(changes), "revisions": revisions}
            elif self.path == "/admin/api/character-statistics" and set(payload) == {"id", "changes", "expected"}:
                with self.server.admin_lock:
                    catalog, result = admin_database.update_character_statistics(
                        self.server.db, payload["id"], payload["changes"], payload["expected"])
                    atlas.publish(self.server, catalog)
            elif self.path == "/admin/api/character-initial-values" and set(payload) == {"id", "changes", "expected"}:
                with self.server.admin_lock:
                    _validate_initial_model(self, payload)
                    catalog, result = admin_database.update_character_initial_values(
                        self.server.db, payload["id"], payload["changes"], payload["expected"])
                    atlas.publish(self.server, catalog)
                    result["costume_model_id"] = self.server.character_catalog[payload["id"]].get("costume_model_id")
            elif self.path == "/admin/api/character-create":
                with self.server.admin_lock:
                    _validate_base_models(payload.get("id"), payload.get("model_id"))
                    catalog = admin_database.create_character(
                        self.server.db, payload, getattr(self.server.resource_catalog, "complete_models", None))
                    atlas.publish(self.server, catalog)
                result = {"id": payload["id"]}
            elif self.path == "/admin/api/character-copy" and set(payload) == {"id", "source_id", "collection_no", "expected"}:
                with self.server.admin_lock:
                    _validate_base_models(payload["id"], payload["source_id"])
                    catalog = admin_database.copy_character(
                        self.server.db, payload["id"], payload["source_id"], payload["collection_no"], payload["expected"])
                    atlas.publish(self.server, catalog)
                result = {"created": 1}
            elif self.path == "/admin/api/character-delete" and set(payload) == {"id", "expected"}:
                with self.server.admin_lock:
                    catalog = admin_database.delete_character(
                        self.server.db, payload["id"], payload["expected"])
                    atlas.publish(self.server, catalog)
                result = {"deleted": 1}
            elif self.path == "/admin/api/player" and set(payload) == {"user_id", "changes"}:
                admin_database.update_player(self.server.db, payload["user_id"], payload["changes"])
                result = {"updated": 1}
            elif self.path == "/admin/api/player-section" and set(payload) == {"user_id", "section", "changes", "expected"}:
                result = player_database.update_section(self.server.db, payload["user_id"],
                    payload["section"], payload["changes"], payload["expected"])
            elif self.path == "/admin/api/mail-edit" and set(payload) == {"user_id", "uid", "changes", "expected"}:
                result = player_database.update_mail(self.server.db, payload["user_id"],
                    payload["uid"], payload["changes"], payload["expected"])
            elif self.path == "/admin/api/gacha-pools" and set(payload) - {"kind"} == {"active", "pools", "expected"}:
                kind = payload.get("kind", "friend")
                with self.server.admin_lock:
                    result = database.gacha.save_pools(
                        self.server.db, kind, payload["active"], payload["pools"], payload["expected"],
                        set(gacha.eligible_ids(gacha.draw_catalog(self.server), kind)))
            elif self.path == "/admin/api/gacha-config" and set(payload) - {"kind"} == {"changes", "expected"}:
                kind = payload.get("kind", "friend")
                with self.server.admin_lock:
                    eligible = set(gacha.eligible_ids(gacha.draw_catalog(self.server), kind))
                    result = player_database.update_gacha_config(
                        self.server.db, payload["changes"], payload["expected"], kind, eligible=eligible)
            elif self.path == "/admin/api/player-instance" and set(payload) == {"user_id", "char_id", "serial_no", "changes", "expected"}:
                result = inventory_database.update_instances(self.server.db, payload["user_id"], [
                    {key: value for key, value in payload.items() if key != "user_id"}])["instances"][0]
            elif self.path == "/admin/api/player-formation" and set(payload) == {"user_id", "changes", "expected"}:
                result = inventory_database.update_formation(
                    self.server.db, payload["user_id"], payload["changes"], payload["expected"])
            elif self.path == "/admin/api/player-tutorial" and set(payload) == {"user_id", "changes", "expected", "confirmed_complete"}:
                result = tutorial_database.update_tutorial(
                    self.server.db, payload["user_id"], payload["changes"], payload["expected"], payload["confirmed_complete"])
            elif (self.path == "/admin/api/skill-type" and payload.get("kind") == "skillType"
                  and set(payload) == {"id", "kind", "name", "description", "expected"}):
                with self.server.admin_lock:
                    admin_database.update_skill_type(self.server.db, payload["id"], payload["name"],
                                                     payload["description"], payload["expected"])
                result = {"updated": 1}
            elif self.path == "/admin/api/skill-level" and set(payload) == {"source_id", "level", "expected"}:
                with self.server.admin_lock:
                    catalog, identifier = admin_database.copy_skill(
                        self.server.db, None, "skill", payload["source_id"], payload["expected"], level=payload["level"])
                    atlas.publish(self.server, catalog)
                result = {"id": identifier}
            elif action == "record" and set(payload) == {"id", "kind", "name", "description", "expected"}:
                with self.server.admin_lock:
                    catalog, revision = admin_database.update_skill_text(
                        self.server.db, payload["id"], payload["kind"], payload["name"],
                        payload["description"], payload["expected"])
                    atlas.publish(self.server, catalog)
                result = {"updated": 1, "revision": revision}
            elif action == "effect" and set(payload) == {"id", "kind", "changes", "expected"}:
                with self.server.admin_lock:
                    catalog, result = admin_database.update_skill_effect(
                        self.server.db, payload["id"], payload["kind"], payload["changes"], payload["expected"])
                    atlas.publish(self.server, catalog)
            elif self.path == "/admin/api/skill-presets" and set(payload) == {"expected"}:
                with self.server.admin_lock:
                    catalog = admin_database.add_skill_presets(
                        self.server.db, payload["expected"])
                    atlas.publish(self.server, catalog)
                result = {"created": len(payload["expected"])}
            elif action == "copy" and set(payload) == {"id", "kind", "source_id", "expected"}:
                with self.server.admin_lock:
                    catalog = admin_database.copy_skill(
                        self.server.db, payload["id"], payload["kind"], payload["source_id"], payload["expected"])
                    atlas.publish(self.server, catalog)
                result = {"created": 1}
            elif action == "delete" and set(payload) == {"id", "kind", "expected"}:
                with self.server.admin_lock:
                    catalog = admin_database.delete_skill(
                        self.server.db, payload["id"], payload["kind"], payload["expected"])
                    atlas.publish(self.server, catalog)
                result = {"deleted": 1}
            elif self.path == "/admin/api/mail-draft" and set(payload) == {"user_id", "draft", "expected"}:
                revision = admin_database.update_mail_draft(self.server.db, payload["user_id"],
                                                            payload["draft"], payload["expected"])
                result = {"revision": revision}
            elif (self.path == "/admin/api/mail"
                  and set(payload) == {"user_id", "uid", "subject", "body", "received_at", "money", "anitama"}):
                admin_database._user_id(payload["user_id"])
                if (not isinstance(payload["uid"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", payload["uid"])
                        or not isinstance(payload["subject"], str) or not 1 <= len(payload["subject"]) <= 100
                        or not isinstance(payload["body"], str) or len(payload["body"]) > 4000
                        or not isinstance(payload["received_at"], str)
                        or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", payload["received_at"])):
                    raise ValueError("invalid mail fields")
                try:
                    datetime.fromisoformat(payload["received_at"][:-1] + "+00:00")
                except ValueError:
                    raise ValueError("invalid mail date") from None
                if mail.deliver(self.server.db, payload["user_id"], payload["uid"], payload["subject"],
                                payload["body"], payload["received_at"], False,
                                money=payload["money"], anitama=payload["anitama"]) is None:
                    raise LookupError("player not found")
                result = {"delivered": 1}
            else:
                raise ValueError("invalid request fields")
            self.respond(200, result)
        except (ValueError, OverflowError, LookupError, UnicodeError, OSError, sqlite3.Error) as error:
            self._admin_failure(error)
