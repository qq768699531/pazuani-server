"""Server-only atlas policy. Costume artwork stays linked to its base character."""
from collections import defaultdict
from urllib.parse import parse_qs

from character_collection import COSTUME_OFFSET, is_costume
from database import atlas
from .resources import _model_images


def images(server):
    resources = server.preview_catalog
    return _model_images(resources) if getattr(resources, "configured", False) else {}


def publish(server, catalog, state=None):
    if state is None:
        state = atlas.load(server.db)
    complete = getattr(server.resource_catalog, "complete_models", None)
    excluded = set(state["archived"])
    if complete is not None:
        excluded.update(key for key, row in catalog.items() if row["model_id"] not in complete)
    # Keep legacy rows available for stock, history, story and skill references.
    projected = {}
    for key, row in catalog.items():
        if is_costume(key, row):
            excluded.add(key)
        paired = row["model_id"] + COSTUME_OFFSET
        if key not in excluded and complete and paired in complete:
            row = dict(row, costume_model_id=paired)
        elif "costume_model_id" in row:
            row = row.copy()
            del row["costume_model_id"]
        if bool(row.get("resource_only")) != (key in excluded):
            row = dict(row, resource_only=key in excluded)
        projected[key] = row
    artwork = images(server)
    server.raid_monsters = tuple(m for m in state["monsters"] if m["enabled"]
                                and m["template_id"] in projected and available(m, artwork))
    server.character_catalog = projected


def available(row, artwork):
    return all("portrait" in artwork.get(row[field], ()) for field in ("model_id", "battle_model_id"))


def excluded(server):
    return [key for key, row in server.character_catalog.items() if row.get("resource_only")]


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


def view(server, query):
    args = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=6)
    if not args.keys() <= {"kind", "search", "filter", "page", "focus", "page_size"} or any(len(v) != 1 for v in args.values()):
        raise ValueError("invalid atlas query")
    kind = args.get("kind", [""])[0]
    term = args.get("search", [""])[0].strip().casefold()
    mode = args.get("filter", ["all"])[0]
    size = page_size(args, 12)
    page = int(args.get("page", ["1"])[0])
    if not 1 <= page <= 1000000 or len(term) > 100:
        raise ValueError("invalid atlas page or search")
    state = atlas.load(server.db)
    artwork = images(server)
    rows = []
    if kind == "monsters":
        for m in state["monsters"]:
            if term and term not in m["name"].casefold() and term not in (
                    str(m["id"]), str(m["model_id"]), str(m["battle_model_id"])):
                continue
            rows.append(dict(m, available=available(m, artwork) and m["template_id"] in server.character_catalog))
    elif kind == "models" and mode in ("all", "pending", "portrait", "complete", "linked", "archived"):
        by_model, links = defaultdict(list), defaultdict(list)
        archived = set(state["archived"])
        for key, row in server.character_catalog.items():
            if is_costume(key, row):
                continue
            if row.get("costume_model_id"):
                links[row["costume_model_id"]].append(dict(kind="characters", id=key, name=row["name"],
                                                           usage="换装模型", playable=True))
            by_model[row["model_id"]].append(dict(id=key, name=row["name"], archived=key in archived,
                                                   playable=not row.get("resource_only", False)))
            if row.get("awake_model_id"):
                links[row["awake_model_id"]].append(dict(kind="characters", id=key, name=row["name"],
                                                         usage="觉醒模型", playable=not row.get("resource_only")))
        for monster in state["monsters"]:
            display, battle = monster["model_id"], monster["battle_model_id"]
            for model in sorted({display, battle}):
                usage = "展示和战斗" if display == battle else ("展示模型" if model == display else "战斗模型")
                links[model].append(dict(kind="monsters", id=monster["id"], name=monster["name"], usage=usage))
        for key in sorted(artwork.keys() | by_model.keys() | links.keys()):
            parts = artwork.get(key, set())
            characters = by_model.get(key, [])
            refs = links.get(key, [])
            if term and term not in str(key) and not any(term in c["name"].casefold() or term == str(c["id"]) for c in characters) and not any(
                    term in ref["name"].casefold() or term == str(ref["id"]) for ref in refs):
                continue
            linked = bool(refs or any(c["playable"] for c in characters))
            tags = {"all", "linked" if linked else "pending"}
            if any(c["archived"] for c in characters):
                tags.add("archived")
            if parts == {"portrait"}:
                tags.add("portrait")
            if len(parts) == 2:
                tags.add("complete")
            if mode in tags:
                rows.append(dict(id=key, images=sorted(parts), characters=characters, links=refs, pending=not linked))
    else:
        raise ValueError("invalid atlas kind")
    if "focus" in args:
        page = focus_page([row["id"] for row in rows], args["focus"][0], size)
    start = (page - 1) * size
    return dict(items=rows[start:start + size], total=len(rows), page=page, page_size=size, revision=state["revision"])


def save(server, payload):
    if set(payload) != {"operation", "item", "expected"} or not isinstance(payload["item"], dict):
        raise ValueError("invalid atlas request")
    op, item = payload["operation"], payload["item"]
    if op == "transfer":
        rows = item.get("characters")
        if set(item) != {"characters"} or not isinstance(rows, list) or not rows:
            raise ValueError("请选择要转入的武将")
        artwork = images(server)
        models = {}
        for row in rows:
            if (not isinstance(row, dict) or set(row) != {"id", "model_id"}
                    or any(type(v) is not int or not 0 < v < 2**31 for v in row.values())
                    or row["id"] in models or "portrait" not in artwork.get(row["model_id"], ())):
                raise ValueError("武将编号重复或立绘不可用")
            if is_costume(row["id"], row):
                raise ValueError("换装资源不能作为独立武将转入")
            models[row["id"]] = row["model_id"]
        state = atlas.save(server.db, op, models, payload["expected"])
        publish(server, server.character_catalog, state)
        return {"revision": state["revision"], "transferred": len(models)}
    if op in ("create", "update"):
        fields = {"id", "name", "template_id", "model_id", "battle_model_id", "attribute",
                  "hp", "attack", "defense", "money", "enabled"}
    elif op in ("archive", "restore"):
        fields = {"id", "model_id"}
    elif op == "delete":
        fields = {"id"}
    else:
        raise ValueError("invalid atlas operation")
    if set(item) != fields or any(type(item[k]) is not int or not 0 <= item[k] < 2**31
                                  for k in fields - {"name", "enabled"}) or not item["id"]:
        raise ValueError("编号和数值须为有效整数")
    if op in ("create", "update"):
        name = item["name"]
        if (not isinstance(name, str) or not name.strip() or len(name) > 100 or not name.isprintable()
                or type(item["enabled"]) is not bool or not item["hp"] or item["attribute"] > 4
                or item["template_id"] not in server.character_catalog):
            raise ValueError("请检查妖魔名称、属性、生命、奖励和技能来源")
        if not available(item, images(server)):
            raise ValueError("展示和战斗模型都需要大立绘")
    elif op == "restore":
        if len(images(server).get(item["model_id"], ())) != 2:
            raise ValueError("恢复为武将需要完整的立绘和头像")
    if op in ("archive", "restore") and is_costume(item["id"], item):
        raise ValueError("换装资源不能作为独立武将")
    state = atlas.save(server.db, op, item, payload["expected"])
    publish(server, server.character_catalog, state)
    return {"revision": state["revision"]}
