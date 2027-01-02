"""Character list, detail and revision-checked edits."""
import json
import re
from urllib.parse import parse_qs

from game import character_collection, definition_edits as definitions
from . import atlas


WRITE = {
    "/admin/api/character-initial-values",
    "/admin/api/character-statistics",
    "/admin/api/characters",
}


def _character_page(self, query):
    intervals = ("id", "collection_no")
    allowed = {"search", "page", "focus", "page_size", "sort", "desc", "attribute", "star_level"}
    if (set(query) - allowed - atlas.range_fields(*intervals) or any(len(values) != 1 for values in query.values())
            or not re.fullmatch(r"[0-9]{1,10}", query.get("page", ["1"])[0])):
        raise ValueError("invalid query")
    size = atlas.page_size(query, definitions.CHARACTER_PAGE_SIZE)
    page = int(query.get("page", ["1"])[0])
    search = query.get("search", [""])[0]
    excluded = atlas.excluded(self.server)
    options = atlas.list_options(query, intervals=intervals, attribute=(0, 4), star_level=(1, 7))
    if "focus" in query:
        if search or options:
            raise ValueError("定位武将时不能同时搜索、筛选或排序")
        ids = sorted(self.server.character_catalog.keys() - set(excluded))
        page = atlas.focus_page(ids, query["focus"][0], size)
    return definitions.list_characters(self.server.db, search, page, excluded, size, **options)


def serve(self, parsed, match):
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
        if character_collection.is_artwork_only(key, row):
            raise LookupError("附属图片请从对应武将查看")
        result = definitions.character_detail(self.server.db, key)
    if requested == [version] and versions is atlas.versions(self.server):
        self._admin_send(json.dumps(result, separators=(",", ":")).encode(), "application/json", immutable=True)
    else:
        self.respond(200, result)


def edit(server, path, payload):
    fields = set(payload)
    if path == "/admin/api/characters" and fields == {"id", "changes", "expected"}:
        definitions.validate_initial_model(payload["changes"], getattr(server.resource_catalog, "complete_models", None))
        _, result = atlas.edit(server, definitions.update_character_form,
                               payload["id"], payload["changes"], payload["expected"],
                               ids=[payload["id"]], listing=True)
    elif path == "/admin/api/characters" and fields == {"changes"}:
        changes = payload["changes"]
        if not isinstance(changes, list) or len(changes) != 1:
            raise ValueError("expected one character change")
        change = changes[0]
        if (not isinstance(change, dict) or not isinstance(change.get("expected"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", change["expected"])):
            raise ValueError("character revision required")
        _, revisions = atlas.edit(server, definitions.update_characters, changes,
                                  ids=[change.get("id")], listing=True)
        result = {"updated": len(changes), "revisions": revisions}
    elif path == "/admin/api/character-statistics" and fields == {"id", "changes", "expected"}:
        _, result = atlas.edit(server, definitions.update_character_statistics,
                               payload["id"], payload["changes"], payload["expected"], ids=[payload["id"]])
    elif path == "/admin/api/character-initial-values" and fields == {"id", "changes", "expected"}:
        definitions.validate_initial_model(payload["changes"], getattr(server.resource_catalog, "complete_models", None))
        _, result = atlas.edit(server, definitions.update_character_initial_values,
                               payload["id"], payload["changes"], payload["expected"],
                               ids=[payload["id"]], listing=isinstance(payload["changes"], dict)
                               and "model_id" in payload["changes"])
    else:
        raise ValueError("invalid request fields")
    return result
