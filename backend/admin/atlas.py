"""Server-only atlas policy. Roles are not inferred from ID ranges."""
from collections import defaultdict
from urllib.parse import parse_qs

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


def view(server, query):
    args = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=4)
    if not args.keys() <= {"kind", "search", "filter", "page"} or any(len(v) != 1 for v in args.values()):
        raise ValueError("invalid atlas query")
    kind = args.get("kind", [""])[0]
    term = args.get("search", [""])[0].strip().casefold()
    mode = args.get("filter", ["all"])[0]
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
            by_model[row["model_id"]].append(dict(id=key, name=row["name"], archived=key in archived,
                                                   playable=not row.get("resource_only", False)))
            if row.get("awake_model_id"):
                links[row["awake_model_id"]].append("觉醒 #" + str(key))
        for monster in state["monsters"]:
            for model in {monster["model_id"], monster["battle_model_id"]}:
                links[model].append(f'妖魔 #{monster["id"]} {monster["name"]}')
        for key in sorted(artwork.keys() | by_model.keys() | links.keys()):
            parts = artwork.get(key, set())
            characters = by_model.get(key, [])
            refs = links.get(key, [])
            if term and term not in str(key) and not any(term in c["name"].casefold() for c in characters) and not any(
                    term in name.casefold() for name in refs):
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
    start = (page - 1) * 12
    return dict(items=rows[start:start+12], total=len(rows), page_size=12, revision=state["revision"])


def save(server, payload):
    if set(payload) != {"operation", "item", "expected"} or not isinstance(payload["item"], dict):
        raise ValueError("invalid atlas request")
    op, item = payload["operation"], payload["item"]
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
    state = atlas.save(server.db, op, item, payload["expected"])
    publish(server, server.character_catalog, state)
    return {"revision": state["revision"]}
