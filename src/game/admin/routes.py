"""Management routes for the /admin subtree."""

import hashlib
import ipaddress
import json
import logging
import re
import secrets
from database.core import StorageError
from urllib.parse import parse_qs, urlsplit

from database import admin_definitions as admin_database
from . import preview as admin_preview
from . import atlas, public, image_versions, resources, stories
from . import friends
from database import admin_items as items
from database import admin_player as player_database
from database import admin_inventory as inventory_database
from database import admin_tutorial as tutorial_database
from game import character_boost
from game import gifts
from database import gift_store
import database.chara_boost
import database.login_rewards
import database.gacha
from game import gacha
from game import service
from game import account_deletion
from game.http_content import send_content


_DETAIL = re.compile(r"/admin/api/characters/([0-9]{1,10})\Z")
_STAR_DETAIL = re.compile(r"/admin/api/stars/([0-9]{1,10})\Z")
_PREVIEW = re.compile(r"/admin/api/characters/([0-9]{1,10})/(portrait|avatar)\Z")
_MODEL_PREVIEW = re.compile(r"/admin/api/resources/model/([1-9][0-9]{0,9})/(portrait|avatar)\Z")
_SPECIAL_ICON = re.compile(r"/admin/api/special-types/([0-9]{1,2})/icon\Z")
_ATTRIBUTE_ICON = re.compile(r"/admin/api/attribute-icons/([0-9]{1,2})\Z")
_MAX_BODY = 32768
_ABILITY_ROUTES = {
    f"/admin/api/{kind}{suffix}": (kind, action)
    for kind in ("skill", "special")
    for suffix, action in (("s", "record"), ("-effect", "effect"))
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


def _character_page(self, query):
    intervals = ("id", "collection_no")
    allowed = {"search", "page", "focus", "page_size", "sort", "desc", "attribute", "star_level"}
    if (set(query) - allowed - atlas.range_fields(*intervals) or any(len(values) != 1 for values in query.values())
            or not re.fullmatch(r"[0-9]{1,10}", query.get("page", ["1"])[0])):
        raise ValueError("invalid query")
    size = atlas.page_size(query, admin_database.CHARACTER_PAGE_SIZE)
    page = int(query.get("page", ["1"])[0])
    search = query.get("search", [""])[0]
    excluded = atlas.excluded(self.server)
    options = atlas.list_options(query, intervals=intervals, attribute=(0, 4), star_level=(1, 7))
    if "focus" in query:
        if search or options:
            raise ValueError("定位武将时不能同时搜索、筛选或排序")
        ids = sorted(self.server.character_catalog.keys() - set(excluded))
        page = atlas.focus_page(ids, query["focus"][0], size)
    return admin_database.list_characters(self.server.db, search, page, excluded, size, **options)


def _serve_characters(self, parsed, match):
    query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
    requested = query.pop("v", [])
    if requested and (len(requested) != 1 or not re.fullmatch(r"[0-9a-f]{24}", requested[0])):
        raise ValueError("invalid character version")
    if match and query:
        raise ValueError("query not allowed")
    with self.server.admin_lock:
        versions = atlas.versions(self.server)
        if match:
            key = int(match[1])
            row = self.server.character_catalog.get(key, {})
            version = versions["ids"].get(str(key), versions["detail"])
        else:
            version = versions["list"]
            result = _character_page(self, query)
    if match:
        if atlas.is_costume(key, row):
            raise LookupError("觉醒图片请从对应武将查看")
        result = admin_database.character_detail(self.server.db, key)
        result["costume_model_id"] = row.get("costume_model_id")
    if requested == [version] and versions is atlas.versions(self.server):
        self._admin_send(json.dumps(result, separators=(",", ":")).encode(), "application/json", immutable=True)
    else:
        self.respond(200, result)


def _require_pool(path, kind):
    if not isinstance(kind, str) or kind not in database.gacha.configs(path):
        raise ValueError("未知卡池类型")


def _pool_form(self, kind):
    _require_pool(self.server.db, kind)
    eligible = set(gacha.eligible_ids(self.server.character_catalog, kind))
    return player_database.pool_form(self.server.db, kind, eligible)


def _serve_gacha(self, parsed):
    query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
    with self.server.admin_lock:
        if parsed.path == "/admin/api/gacha-kinds":
            if query:
                raise ValueError("无效的卡池查询")
            catalog = self.server.character_catalog
            result = player_database.gacha_kinds(
                self.server.db, set(gacha.pool_ids(catalog)), set(gacha.eligible_ids(catalog, "stepup")))
        else:
            if query and (set(query) != {"kind"} or len(query["kind"]) != 1):
                raise ValueError("无效的卡池查询")
            kind = query.get("kind", ["friend"])[0]
            _require_pool(self.server.db, kind)
            catalog = self.server.character_catalog
            eligible = set(gacha.eligible_ids(catalog, kind))
            if parsed.path == "/admin/api/gacha-config":
                result = player_database.gacha_config(self.server.db, kind, eligible=eligible)
            else:
                result = database.gacha.pools_for(self.server.db, kind)
                result["characters"] = [
                    {"id": key, "name": catalog[key]["param"]["em_name"], "star": catalog[key]["star_level"]}
                    for key in sorted(eligible)]
    self.respond(200, result)


def _validate_initial_model(self, payload):
    if isinstance(payload["changes"], dict) and "model_id" in payload["changes"]:
        models = getattr(self.server.resource_catalog, "complete_models", None)
        value = str(payload["changes"]["model_id"])
        if re.fullmatch(r"[0-9]{1,10}", value) and int(value) >= atlas.COSTUME_OFFSET:
            raise ValueError("觉醒图片不能作为基础模型")
        if models is not None and (not re.fullmatch(r"[0-9]{1,10}", value) or int(value) not in models):
            raise ValueError("武将需要完整立绘和头像")


class AdminHandler:
    def _admin_access(self, write=False):
        gateway = getattr(self.server, "admin_gateway", None)
        if gateway is not None:
            keys = self.headers.get_all("X-Pazuani-Gateway", [])
            if not gateway or len(keys) != 1 or not keys[0].isascii() or not secrets.compare_digest(keys[0], gateway):
                return False
        policy = self.server.game_endpoint
        bind = policy.address[0]
        if not ipaddress.IPv4Address(bind).is_unspecified and self.connection.getsockname()[0] != bind:
            return False
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or not policy.accepts(self.client_address[0], hosts[0]):
            return False
        origins = self.headers.get_all("Origin", [])
        if write or origins:
            if (len(origins) != 1 or origins[0].lower() not in policy.origins
                    or policy.authority(hosts[0]) != urlsplit(origins[0]).netloc.lower()):
                return False
        fetch_sites = self.headers.get_all("Sec-Fetch-Site", [])
        return len(fetch_sites) <= 1 and (not fetch_sites or fetch_sites[0].lower() in ("same-origin", "none"))

    def log_request(self, code="-", size="-"):
        if getattr(self, "path", "").partition("?")[0].startswith("/admin"):
            logging.info("HTTP method=%s path=/admin status=%s handler=admin",
                         getattr(self, "command", "-"), code)
            return
        super().log_request(code, size)

    def _admin_send(self, data, content_type, *, immutable=False):
        # Hash the rendered PNG, including crop and tint, rather than its source bundle.
        digest = hashlib.sha256(data).hexdigest() if content_type.startswith("image/") else None
        send_content(self, data, content_type, digest=digest, immutable=immutable, headers=(
            ("X-Content-Type-Options", "nosniff"),
            ("Content-Security-Policy", "default-src 'self'; img-src 'self'; "
             "style-src 'self' 'unsafe-inline'; script-src 'none'; base-uri 'none'; frame-ancestors 'none'"),
        ))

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
        parsed = urlsplit(self.path)
        if not (parsed.path == "/admin" or parsed.path.startswith("/admin/")):
            return super().do_GET()
        self.request_handler = "admin"
        if not self._admin_access():
            self.respond(403, {"error": "administration origin or host not allowed"})
            return
        try:
            if parsed.path == "/admin/api/public-catalog":
                if not getattr(self.server, "admin_gateway", None):
                    raise LookupError("catalog unavailable")
                self.respond(200, atlas.public_page(self.server, parsed.query))
                return
            picture = re.fullmatch(r"/admin/catalog/([1-9][0-9]{0,9})/(avatar|portrait)", parsed.path)
            if picture:
                key = int(picture[1])
                row = self.server.character_catalog.get(key)
                if not getattr(self.server, "admin_gateway", None) or not atlas.public_character(key, row):
                    raise LookupError("character not found")
                data, mime, immutable = self.server.catalog_files.picture(
                    key, row["model_id"], picture[2], parsed.query)
                self._admin_send(data, mime, immutable=immutable)
                return
            if parsed.path == "/admin":
                if parsed.query:
                    raise ValueError("query not allowed")
                self.send_response(303)
                self.send_header("Location", "/admin/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if parsed.path == "/admin/api/image-versions":
                if not re.fullmatch(r"v=[0-9a-f]{24}", parsed.query):
                    raise ValueError("invalid manifest version")
                version, data = image_versions.manifest(self.server)
                self._admin_send(data, "application/json", immutable=parsed.query == "v=" + version)
                return
            if parsed.path == "/admin/":
                self._admin_send(public.catalog(self.server, parsed.query), "text/html; charset=utf-8")
                return
            story = re.fullmatch(r"/admin/api/story-form/([0-9]{1,10})", parsed.path)
            if story and not parsed.query:
                with self.server.admin_lock:
                    result = stories.form(self.server, int(story[1]))
                self.respond(200, result)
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
            if parsed.path == "/admin/api/studio-versions" and not parsed.query:
                version, _ = image_versions.manifest(self.server)
                self.respond(200, dict(atlas.versions(self.server), images=version))
                return
            if parsed.path == "/admin/api/character-versions" and not parsed.query:
                self.respond(200, atlas.versions(self.server))
                return
            form = re.fullmatch(r"/admin/api/character-form/([0-9]{1,10})", parsed.path)
            if form and not parsed.query:
                key = int(form[1])
                row = self.server.character_catalog.get(key, {})
                if atlas.is_costume(key, row):
                    raise LookupError("觉醒图片请从对应武将查看")
                form_data = admin_database.character_detail(self.server.db, key, form=True)
                if str(row.get("model_id")) == form_data["model_id"]:
                    form_data["costume_model_id"] = row.get("costume_model_id")
                self.respond(200, form_data)
                return
            detail = _DETAIL.fullmatch(parsed.path)
            if parsed.path == "/admin/api/characters" or detail:
                return _serve_characters(self, parsed, detail)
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
                result = admin_database.player_detail(self.server.db, query["id"][0])
                with database.core.connect(self.server.db) as db:
                    result["deletion_deadline"] = account_deletion.deadline(db, result["user_id"])
                self.respond(200, result)
                return
            if parsed.path == "/admin/api/player-state":
                query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
                if set(query) != {"id"} or len(query["id"]) != 1:
                    raise ValueError("invalid query")
                self.respond(200, player_database.player_state(self.server.db, query["id"][0]))
                return
            if parsed.path == "/admin/api/gifts":
                self.respond(200, gifts.admin(self.server))
                return
            if parsed.path == "/admin/api/login-rewards":
                query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
                if set(query) != {"month"} or len(query["month"]) != 1:
                    raise ValueError("请选择一个月份")
                self.respond(200, database.login_rewards.get(self.server.db, query["month"][0]))
                return
            if parsed.path == "/admin/api/chara-boost":
                if parsed.query:
                    raise ValueError("query not allowed")
                with self.server.admin_lock:
                    result = character_boost.admin_data(self.server)
                self.respond(200, result)
                return
            pool = re.fullmatch(r"/admin/api/pool-form/([a-z0-9_]{1,96})", parsed.path)
            if pool and not parsed.query:
                with self.server.admin_lock:
                    result = _pool_form(self, pool[1])
                self.respond(200, result)
                return
            if parsed.path in ("/admin/api/gacha-pools", "/admin/api/gacha-config", "/admin/api/gacha-kinds"):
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
            attribute = _ATTRIBUTE_ICON.fullmatch(parsed.path)
            special = _SPECIAL_ICON.fullmatch(parsed.path)
            model = _MODEL_PREVIEW.fullmatch(parsed.path)
            character_match = _PREVIEW.fullmatch(parsed.path)
            if attribute or special or model or character_match:
                query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
                versions = query.pop("v", [])
                if versions and (len(versions) != 1 or not re.fullmatch(r"[0-9a-f]{24}", versions[0])):
                    raise ValueError("invalid image version")
                if query and not special:
                    raise ValueError("query not allowed")
            if attribute:
                with self.server.preview_lock:
                    data = admin_preview.attribute_icon(self.server.preview_atlas_root, int(attribute[1]))
                self._admin_send(data, "image/png", immutable=versions == [image_versions.digest(data)])
                return
            if special:
                if (set(query) != {"attribute"} or len(query["attribute"]) != 1
                        or not re.fullmatch(r"-?[0-9]{1,10}", query["attribute"][0])):
                    raise ValueError("invalid character attribute")
                with self.server.preview_lock:
                    data = admin_preview.special_icon(self.server.preview_atlas_root, int(special[1]),
                                                      int(query["attribute"][0]))
                self._admin_send(data, "image/png", immutable=versions == [image_versions.digest(data)])
                return
            if character_match or (model and int(model[1]) < 2 ** 31):
                match = character_match or model
                character = (self.server.character_catalog.get(int(match[1])) if character_match
                             else {"model_id": int(match[1])})
                if character is None:
                    raise LookupError("character not found")
                immutable = False
                if versions:
                    image_versions.manifest(self.server)
                    immutable = versions[0] == self.server.image_versions[match[2]].get(character["model_id"])
                with self.server.preview_lock:
                    data = admin_preview.character_image(self.server.preview_catalog, character, match[2],
                                                          self.server.preview_metadata)
                self._admin_send(data, "image/png", immutable=immutable)
                return
            if parsed.query:
                raise ValueError("query not allowed")
            match = _STAR_DETAIL.fullmatch(parsed.path)
            if match:
                self.respond(200, admin_database.star_definition(int(match[1])))
                return
            raise LookupError("administration route not found")
        except (ValueError, LookupError, OSError, StorageError) as error:
            self._admin_failure(error)

    def do_POST(self):
        if not self.path.startswith("/admin/"):
            return super().do_POST()
        self.request_handler = "admin"
        if not self._admin_access(write=True):
            self.respond(403, {"error": "administration origin or host not allowed"})
            return
        try:
            if self.path not in {"/admin/api/characters", "/admin/api/player", "/admin/api/player-withdraw-deletion",
                                 "/admin/api/items", "/admin/api/stories",
                                 *_ABILITY_ROUTES, "/admin/api/player-section",
                                 "/admin/api/mail-edit", "/admin/api/gacha-config", "/admin/api/gacha-pools",
                                 "/admin/api/gacha-kinds", "/admin/api/chara-boost", "/admin/api/player-instance",
                                 "/admin/api/login-rewards", "/admin/api/gifts",
                                 "/admin/api/player-formation", "/admin/api/player-tutorial",
                                 "/admin/api/character-statistics", "/admin/api/character-initial-values",
                                 "/admin/api/skill-type"}:
                raise LookupError("administration route not found")
            limit = 2**21 if self.path in ("/admin/api/gacha-pools", "/admin/api/stories", "/admin/api/chara-boost") else _MAX_BODY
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
            if self.path == "/admin/api/stories" and set(payload) == {"part", "expected", "changes"}:
                with self.server.admin_lock:
                    result = stories.save_form(self.server, **payload)
            elif self.path == "/admin/api/stories" and set(payload) == {"event", "expected", "stages", "actors", "dialogue"}:
                with self.server.admin_lock:
                    result = stories.save(self.server, **payload)
            elif self.path == "/admin/api/items" and set(payload) == {"item_id", "values", "expected"}:
                result = items.save(self.server.db, **payload)
            elif self.path == "/admin/api/characters" and set(payload) == {"id", "changes", "expected"}:
                _validate_initial_model(self, payload)
                _, result = atlas.edit(self.server, admin_database.update_character_form,
                                       payload["id"], payload["changes"], payload["expected"],
                                       ids=[payload["id"]], listing=True)
            elif self.path == "/admin/api/characters" and set(payload) == {"changes"}:
                changes = payload["changes"]
                if not isinstance(changes, list) or len(changes) != 1:
                    raise ValueError("expected one character change")
                change = changes[0]
                if (not isinstance(change, dict) or not isinstance(change.get("expected"), str)
                        or not re.fullmatch(r"[0-9a-f]{64}", change["expected"])):
                    raise ValueError("character revision required")
                _, revisions = atlas.edit(self.server, admin_database.update_characters, changes,
                                          ids=[change.get("id")], listing=True)
                result = {"updated": len(changes), "revisions": revisions}
            elif self.path == "/admin/api/character-statistics" and set(payload) == {"id", "changes", "expected"}:
                _, result = atlas.edit(self.server, admin_database.update_character_statistics,
                                       payload["id"], payload["changes"], payload["expected"], ids=[payload["id"]])
            elif self.path == "/admin/api/character-initial-values" and set(payload) == {"id", "changes", "expected"}:
                _validate_initial_model(self, payload)
                catalog, result = atlas.edit(self.server, admin_database.update_character_initial_values,
                                             payload["id"], payload["changes"], payload["expected"],
                                             ids=[payload["id"]], listing=isinstance(payload["changes"], dict)
                                             and "model_id" in payload["changes"])
                result["costume_model_id"] = catalog[payload["id"]].get("costume_model_id")
            elif self.path == "/admin/api/player-withdraw-deletion" and set(payload) == {"user_id", "expected"}:
                account_deletion.withdraw(self.server.db, payload["user_id"], payload["expected"])
                result = {"updated": 1}
            elif self.path == "/admin/api/player" and set(payload) == {"user_id", "changes"}:
                admin_database.update_player(self.server.db, payload["user_id"], payload["changes"])
                result = {"updated": 1}
            elif self.path == "/admin/api/player-section" and set(payload) == {"user_id", "section", "changes", "expected"}:
                result = player_database.update_section(self.server.db, payload["user_id"],
                    payload["section"], payload["changes"], payload["expected"])
            elif self.path == "/admin/api/mail-edit" and set(payload) == {"user_id", "uid", "changes", "expected"}:
                result = player_database.update_mail(self.server.db, payload["user_id"],
                    payload["uid"], payload["changes"], payload["expected"])
            elif self.path == "/admin/api/gifts" and set(payload) == {"rows", "materials", "expected"}:
                try:
                    with self.server.admin_lock:
                        result = gifts.admin(self.server, payload)
                except gift_store.Conflict:
                    self.respond(409, {"error": "礼包配置已变更，请重新加载"})
                    return
            elif self.path == "/admin/api/login-rewards" and set(payload) == {"month", "rows", "expected"}:
                try:
                    with self.server.admin_lock:
                        result = database.login_rewards.save(self.server.db, **payload)
                except database.login_rewards.RevisionConflict:
                    self.respond(409, {"error": "该月奖励已变更，请重新加载后再保存"})
                    return
            elif self.path == "/admin/api/chara-boost" and set(payload) == {"rows", "expected"}:
                try:
                    with self.server.admin_lock:
                        result = character_boost.admin_data(self.server, payload)
                except database.chara_boost.RevisionConflict:
                    self.respond(409, {"error": "武将加成配置已变更，请重新加载后再保存"})
                    return
            elif self.path == "/admin/api/gacha-kinds":
                with self.server.admin_lock:
                    if set(payload) == {"delete"}:
                        kind = payload["delete"]
                        _require_pool(self.server.db, kind)
                        database.gacha.delete_pool(self.server.db, kind)
                        result = {"deleted": kind}
                    elif set(payload) in ({"title"}, {"title", "kind"}):
                        kind = payload.get("kind", "stepup")
                        if not isinstance(kind, str) or not isinstance(payload["title"], str):
                            raise ValueError("请检查卡池类型和标题")
                        result = database.gacha.create_pool(self.server.db, payload["title"], kind)
                    else:
                        raise ValueError("invalid request fields")
            elif self.path == "/admin/api/gacha-pools" and set(payload) in (
                    {"kind", "expected", "changes"}, {"kind", "expected", "delete"}):
                kind = payload["kind"]
                if "delete" in payload and payload["delete"] is not True:
                    raise ValueError("无效的删除请求")
                with self.server.admin_lock:
                    _require_pool(self.server.db, kind)
                    eligible = set(gacha.eligible_ids(self.server.character_catalog, kind))
                    result = player_database.edit_pool(self.server.db, kind, payload["expected"],
                                                       payload.get("changes"), eligible, delete="delete" in payload)
            elif self.path == "/admin/api/gacha-pools" and set(payload) == {"kind", "entries", "revision"}:
                kind = payload["kind"]
                with self.server.admin_lock:
                    _require_pool(self.server.db, kind)
                    eligible = set(gacha.eligible_ids(self.server.character_catalog, kind))
                    result = database.gacha.save_pools(
                        self.server.db, kind, payload["entries"], payload["revision"], eligible)
            elif self.path == "/admin/api/gacha-config" and set(payload) - {"kind"} == {"changes", "expected"}:
                kind = payload.get("kind", "friend")
                with self.server.admin_lock:
                    _require_pool(self.server.db, kind)
                    eligible = set(gacha.eligible_ids(self.server.character_catalog, kind))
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
                    atlas.changed(self.server)
                result = {"updated": 1}
            elif action == "record" and set(payload) == {"id", "kind", "name", "description", "expected"}:
                _, revision = atlas.edit(self.server, admin_database.update_skill_text,
                                         payload["id"], payload["kind"], payload["name"],
                                         payload["description"], payload["expected"])
                result = {"updated": 1, "revision": revision}
            elif action == "effect" and set(payload) == {"id", "kind", "changes", "expected"}:
                _, result = atlas.edit(self.server, admin_database.update_skill_effect,
                                       payload["id"], payload["kind"], payload["changes"], payload["expected"])
            else:
                raise ValueError("invalid request fields")
            if action or self.path in {"/admin/api/characters", "/admin/api/character-statistics",
                                      "/admin/api/character-initial-values", "/admin/api/skill-type"}:
                result = {**result, "character_versions": atlas.versions(self.server)}
            self.respond(200, result)
        except (ValueError, OverflowError, LookupError, UnicodeError, OSError, StorageError) as error:
            self._admin_failure(error)
