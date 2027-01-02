"""Management routes for the /admin subtree."""

import hashlib
import ipaddress
import json
import logging
import re
import secrets
from urllib.parse import parse_qs, urlsplit

from database.core import StorageError
from game import character_boost, character_collection, gifts, login_rewards, story_progress
from web.http_content import send_content
from resources import preview
from game import definition_edits as definitions, item_definitions as items
from . import atlas, campaigns, image_versions, public, resources, stories
from . import character_routes, draw_routes, player_routes


_DETAIL = re.compile(r"/admin/api/characters/([0-9]{1,10})\Z")
_STAR_DETAIL = re.compile(r"/admin/api/stars/([0-9]{1,10})\Z")
_PREVIEW = re.compile(r"/admin/api/characters/([0-9]{1,10})/(portrait|avatar)\Z")
_MODEL_PREVIEW = re.compile(r"/admin/api/resources/model/([1-9][0-9]{0,9})/(portrait|avatar)\Z")
_SPECIAL_ICON = re.compile(r"/admin/api/special-types/([0-9]{1,2})/icon\Z")
_ATTRIBUTE_ICON = re.compile(r"/admin/api/attribute-icons/([0-9]{1,2})\Z")
_MAX_BODY = 32768
_CAMPAIGN_EDITS = {
    "/admin/api/gifts": ({"rows", "materials", "expected"}, gifts.Conflict, "礼包配置已变更，请重新加载"),
    "/admin/api/login-rewards": ({"month", "rows", "expected"}, login_rewards.RevisionConflict,
                                 "该月奖励已变更，请重新加载后再保存"),
    "/admin/api/chara-boost": ({"rows", "expected"}, character_boost.RevisionConflict,
                               "武将加成配置已变更，请重新加载后再保存"),
}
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
        if isinstance(error, preview.PreviewError):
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
            if parsed.path == "/admin/api/story-titles" and not parsed.query:
                rows = story_progress.parts(self.server.db)
                self.respond(200, {"titles": {key: row["stage_info"]["stage_name"] for key, row in rows.items()}})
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
                if character_collection.is_artwork_only(key, row):
                    raise LookupError("附属图片请从对应武将查看")
                form_data = definitions.character_detail(self.server.db, key, form=True)
                self.respond(200, form_data)
                return
            detail = _DETAIL.fullmatch(parsed.path)
            if parsed.path == "/admin/api/characters" or detail:
                return character_routes.serve(self, parsed, detail)
            if parsed.path == "/admin/api/items":
                if parsed.query:
                    raise ValueError("query not allowed")
                self.respond(200, items.catalog(self.server.db))
                return
            if parsed.path in player_routes.READ:
                self.respond(200, player_routes.read(self.server, parsed))
                return
            if parsed.path == "/admin/api/gifts":
                self.respond(200, campaigns.gifts(self.server))
                return
            if parsed.path == "/admin/api/login-rewards":
                query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
                if set(query) != {"month"} or len(query["month"]) != 1:
                    raise ValueError("请选择一个月份")
                self.respond(200, login_rewards.get(self.server.db, query["month"][0]))
                return
            if parsed.path == "/admin/api/chara-boost":
                if parsed.query:
                    raise ValueError("query not allowed")
                with self.server.admin_lock:
                    result = campaigns.boosts(self.server)
                self.respond(200, result)
                return
            pool = re.fullmatch(r"/admin/api/pool-form/([a-z0-9_]{1,96})", parsed.path)
            if pool and not parsed.query:
                with self.server.admin_lock:
                    result = draw_routes.pool_form(self.server, pool[1])
                self.respond(200, result)
                return
            if parsed.path in draw_routes.PATHS:
                self.respond(200, draw_routes.read(self.server, parsed))
                return
            if parsed.path == "/admin/api/resources":
                self.respond(200, resources.choices(self.server.db, self.server.preview_catalog, parsed.query))
                return
            if parsed.path in ("/admin/api/skills", "/admin/api/specials"):
                if parsed.query:
                    raise ValueError("query not allowed")
                self.respond(200, definitions.skill_library(self.server.db, _ABILITY_ROUTES[parsed.path][0]))
                return
            if parsed.path == "/admin/api/stars":
                if not parsed.query:
                    self.respond(200, {"stars": definitions.stars(self.server.db)})
                    return
                query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
                if (set(query) - {"search", "page"} or any(len(values) != 1 for values in query.values())
                        or not re.fullmatch(r"[0-9]{1,10}", query.get("page", ["1"])[0])):
                    raise ValueError("invalid query")
                self.respond(200, definitions.list_stars(
                    self.server.db, query.get("search", [""])[0], int(query.get("page", ["1"])[0])))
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
                    data = preview.attribute_icon(self.server.preview_atlas_root, int(attribute[1]))
                self._admin_send(data, "image/png", immutable=versions == [image_versions.digest(data)])
                return
            if special:
                if (set(query) != {"attribute"} or len(query["attribute"]) != 1
                        or not re.fullmatch(r"-?[0-9]{1,10}", query["attribute"][0])):
                    raise ValueError("invalid character attribute")
                with self.server.preview_lock:
                    data = preview.special_icon(self.server.preview_atlas_root, int(special[1]),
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
                    data = preview.character_image(self.server.preview_catalog, character, match[2],
                                                          self.server.preview_metadata)
                self._admin_send(data, "image/png", immutable=immutable)
                return
            if parsed.query:
                raise ValueError("query not allowed")
            match = _STAR_DETAIL.fullmatch(parsed.path)
            if match:
                self.respond(200, definitions.star_definition(self.server.db, int(match[1])))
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
            if self.path not in {*character_routes.WRITE, *player_routes.WRITE, *draw_routes.PATHS,
                                 *_ABILITY_ROUTES, "/admin/api/skill-type", "/admin/api/character-identities",
                                 "/admin/api/items", "/admin/api/stories", *_CAMPAIGN_EDITS}:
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
            elif self.path == "/admin/api/character-identities" and set(payload) in ({"ids"}, {"search"}):
                result = {"identities": definitions.identities(self.server.db, **payload)}
            elif self.path == "/admin/api/items" and set(payload) == {"item_id", "values", "expected"}:
                result = items.save(self.server.db, **payload)
            elif self.path in character_routes.WRITE:
                result = character_routes.edit(self.server, self.path, payload)
            elif self.path in player_routes.WRITE:
                result = player_routes.edit(self.server, self.path, payload)
            elif self.path in _CAMPAIGN_EDITS:
                fields, conflict, message = _CAMPAIGN_EDITS[self.path]
                if set(payload) != fields:
                    raise ValueError("invalid request fields")
                try:
                    with self.server.admin_lock:
                        if self.path == "/admin/api/gifts":
                            result = campaigns.gifts(self.server, payload)
                        elif self.path == "/admin/api/login-rewards":
                            result = login_rewards.save(self.server.db, **payload)
                        else:
                            result = campaigns.boosts(self.server, payload)
                except conflict:
                    self.respond(409, {"error": message})
                    return
            elif self.path in draw_routes.PATHS:
                result = draw_routes.edit(self.server, self.path, payload)
            elif (self.path == "/admin/api/skill-type" and payload.get("kind") == "skillType"
                  and set(payload) == {"id", "kind", "name", "description", "expected"}):
                with self.server.admin_lock:
                    definitions.update_skill_type(self.server.db, payload["id"], payload["name"],
                                                     payload["description"], payload["expected"])
                    atlas.changed(self.server)
                result = {"updated": 1}
            elif action == "record" and set(payload) == {"id", "kind", "name", "description", "expected"}:
                _, revision = atlas.edit(self.server, definitions.update_skill_text,
                                         payload["id"], payload["kind"], payload["name"],
                                         payload["description"], payload["expected"])
                result = {"updated": 1, "revision": revision}
            elif action == "effect" and set(payload) == {"id", "kind", "changes", "expected"}:
                _, result = atlas.edit(self.server, definitions.update_skill_effect,
                                       payload["id"], payload["kind"], payload["changes"], payload["expected"])
            else:
                raise ValueError("invalid request fields")
            if action or self.path in character_routes.WRITE or self.path == "/admin/api/skill-type":
                result = {**result, "character_versions": atlas.versions(self.server)}
            self.respond(200, result)
        except (ValueError, OverflowError, LookupError, UnicodeError, OSError, StorageError) as error:
            self._admin_failure(error)
