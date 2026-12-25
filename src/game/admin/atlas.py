"""Server-only atlas policy. Awakening artwork stays linked to its base character."""
from collections import defaultdict
import secrets
from urllib.parse import parse_qs

from game.character_collection import COSTUME_OFFSET, is_costume
from .resources import _model_images


def publish(server, catalog):
    """缺图武将保留定义，补齐同模型的立绘和头像后即可公开。"""
    complete = getattr(server.resource_catalog, "complete_models", None)
    projected = {}
    for key, row in catalog.items():
        model = row["model_id"]
        unavailable = is_costume(key, row) or (complete is not None and model not in complete)
        paired = model + COSTUME_OFFSET
        if not unavailable and complete and paired in complete:
            row = dict(row, costume_model_id=paired)
        elif "costume_model_id" in row:
            row = row.copy()
            del row["costume_model_id"]
        if bool(row.get("resource_only")) != unavailable:
            row = dict(row, resource_only=unavailable)
        projected[key] = row
    server.character_catalog = projected
    return projected


def versions(server):
    # A new process must not reuse browser entries after an offline database import.
    if not hasattr(server, "character_versions"):
        token = secrets.token_hex(12)
        vars(server).setdefault("character_versions", {"list": token, "detail": token, "ids": {}})
    return server.character_versions


def changed(server, ids=(), *, listing=False):
    """Publish a new snapshot under admin_lock after the database commit."""
    previous = versions(server)
    token = secrets.token_hex(12)
    server.character_versions = {
        "list": token if listing else previous["list"],
        "detail": previous["detail"] if ids else token,
        "ids": {**previous["ids"], **{str(key): token for key in ids}} if ids else {},
    }


def edit(server, write, *args, ids=(), listing=False):
    """Publish only a committed catalog. Readers keep their existing snapshot."""
    with server.admin_lock:
        catalog, result = write(server.db, *args)
        changed(server, ids, listing=listing)
        return publish(server, catalog), result


def excluded(server):
    return [key for key, row in server.character_catalog.items() if row.get("resource_only")]


def public_character(key, row):
    return bool(row and not row.get("resource_only") and not is_costume(key, row)
                and row.get("collection_no", 0) > 0)


def public_page(server, query, *, thumbnails=False):
    from .catalog_files import png_version, thumb_version

    args = parse_qs(query, keep_blank_values=True, max_num_fields=2, strict_parsing=True)
    term = args.get("q", [""])[0].strip().casefold()
    page = int(args.get("page", ["1"])[0])
    if len(term) > 100 or not 1 <= page <= 1000000 or set(args) - {"q", "page"}:
        raise ValueError("invalid catalog request")
    rows = [(row["collection_no"], key, row) for key, row in server.character_catalog.items()
            if public_character(key, row) and (term in row["name"].casefold()
                                              or term == str(row["collection_no"]))]
    rows.sort()
    start = (page - 1) * 24
    visible = rows[start:start + 24]
    images = server.catalog_files.references({key: row["model_id"] for _, key, row in visible})
    items = []
    for number, key, row in visible:
        files = images[key]
        items.append(dict(id=key, number=number, name=row["name"], stars=row["star_level"],
                          avatar=thumb_version(files["avatar"]) if thumbnails else png_version(files["avatar"]),
                          portrait=png_version(files["portrait"])))
    return {"total": len(rows), "page": page, "more": start + 24 < len(rows), "items": items}


def focus_page(ids, raw, size):
    if not raw.isascii() or not raw.isdigit() or len(raw) > 10:
        raise ValueError("无效的关联编号")
    try:
        return ids.index(int(raw)) // size + 1
    except ValueError:
        raise LookupError("关联记录已不存在") from None


def page_size(args, default):
    if "page_size" not in args:
        return default
    raw = args["page_size"][0]
    if not (1 <= len(raw) <= 3 and raw.isascii() and raw.isdecimal() and 1 <= int(raw) <= 200):
        raise ValueError("invalid page size")
    return int(raw)


def range_fields(*columns):
    return {key + suffix for key in columns for suffix in ("_min", "_max")}


def list_options(query, *, intervals=(), **ranges):
    options = {}
    if "sort" in query:
        options["sort"] = query["sort"][0]
    if "desc" in query:
        if "sort" not in query or query["desc"] != ["1"]:
            raise ValueError("invalid order")
        options["desc"] = True
    for key in range_fields(*intervals):
        ranges[key] = (0, 2147483647)
    for key, (low, high) in ranges.items():
        if key not in query:
            continue
        value = query[key][0]
        if not (1 <= len(value) <= 10 and value.isascii() and value.isdecimal() and low <= int(value) <= high):
            raise ValueError("invalid filter")
        options[key] = int(value)
    for key in intervals:
        if options.get(key + "_min", 0) > options.get(key + "_max", 2147483647):
            raise ValueError("invalid filter range")
    return options


def view(server, query):
    intervals = ("id", "links")
    allowed = {"kind", "search", "filter", "page", "focus", "page_size", "sort", "desc", "images"}
    allowed.update(range_fields(*intervals))
    args = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=len(allowed))
    if not args.keys() <= allowed or any(len(v) != 1 for v in args.values()):
        raise ValueError("invalid atlas query")
    kind = args.get("kind", [""])[0]
    term = args.get("search", [""])[0].strip().casefold()
    mode = args.get("filter", ["all"])[0]
    size = page_size(args, 12)
    page = int(args.get("page", ["1"])[0])
    if not 1 <= page <= 1000000 or len(term) > 100:
        raise ValueError("invalid atlas page or search")
    if kind != "models" or mode not in ("all", "pending", "portrait", "complete", "linked", "generated"):
        raise ValueError("invalid atlas kind or filter")
    options = list_options(args, intervals=intervals, images=(0, 2))
    order = {
        "id": lambda row: row["id"],
        "name": lambda row: next((c["name"].casefold() for c in row["characters"] + row["links"]), ""),
        "images": lambda row: len(row["images"]),
        "links": lambda row: len(row["characters"]) + len(row["links"]),
    }.get(options.get("sort", "id"))
    if order is None:
        raise ValueError("invalid model sort")
    resources = server.preview_catalog
    artwork = _model_images(resources) if getattr(resources, "configured", False) else {}
    generated = getattr(resources, "generated_avatars", ())
    by_model, links = defaultdict(list), defaultdict(list)
    for key, row in server.character_catalog.items():
        if is_costume(key, row):
            continue
        character = dict(id=key, name=row["name"], playable=not row.get("resource_only"))
        model = row["model_id"]
        by_model[model].append(character)
        # Admin artwork pairing does not set the in-game awakening state.
        for linked_model in {row.get("costume_model_id"), row.get("awake_model_id")}:
            if linked_model and linked_model != model:
                links[linked_model].append(dict(character, kind="characters", usage="觉醒模型"))

    rows = []
    for key in sorted(artwork.keys() | by_model.keys() | links.keys()):
        parts = artwork.get(key, set())
        characters = by_model.get(key, [])
        refs = links.get(key, [])
        if not options.get("id_min", 0) <= key <= options.get("id_max", 2147483647):
            continue
        if not options.get("links_min", 0) <= len(characters) + len(refs) <= options.get("links_max", 2147483647):
            continue
        if term and term not in str(key) and not any(
                term in c["name"].casefold() or term == str(c["id"]) for c in characters + refs):
            continue
        linked = bool(refs or any(c["playable"] for c in characters))
        tags = {"all", "linked" if linked else "pending"}
        if parts == {"portrait"}:
            tags.add("portrait")
        if len(parts) == 2:
            tags.add("complete")
        if key in generated:
            tags.add("generated")
        if mode in tags and ("images" not in options or len(parts) == options["images"]):
            rows.append(dict(id=key, images=sorted(parts), generated_avatar=key in generated,
                             characters=characters, links=refs, pending=not linked))
    if "sort" in options:
        rows.sort(key=order, reverse=options.get("desc", False))
    if "focus" in args:
        page = focus_page([row["id"] for row in rows], args["focus"][0], size)
    start = (page - 1) * size
    return dict(items=rows[start:start + size], total=len(rows), page=page, page_size=size)
