"""Management forms for gift campaigns and timed character bonuses."""

from database import chara_boost, core, gift_store
from game import character_boost, gifts as gift_rules, server_clock


def gifts(server, changes=None):
    catalog = server.character_catalog or {}
    with core.transaction(server.db, write=changes is not None) as db:
        conn = db.reader() if changes is None else db
        version = gift_store.revision(conn)
        items = gift_store.items(conn)
        if changes is not None:
            gift_rules.validate(changes["rows"], catalog, items, gift_rules.material_map(changes["materials"]))
            gift_store.replace(conn, changes["rows"], changes["materials"], changes["expected"],
                               now=server_clock.unix_seconds())
            version = gift_store.revision(conn)
        rows, materials = gift_store.campaigns(conn), gift_store.materials(conn)
    return dict(revision=version, rows=rows, materials=materials,
                items=[dict(id=k, name=v[1], detail=f"使用类型 {v[0]}") for k, v in items.items()],
                characters=[dict(id=k, name=v["name"], detail=f"最高等级 {v['param']['em_maxlv']}")
                            for k, v in catalog.items() if gift_rules.available(k, v)])


def boosts(server, changes=None):
    catalog = server.character_catalog
    if not catalog:
        raise ValueError("武将定义尚未加载")
    if changes is None:
        rows, revision = chara_boost.read(server.db)
    else:
        if not isinstance(changes["expected"], str) or not changes["expected"]:
            raise ValueError("缺少武将加成配置版本")
        character_boost.validate(changes["rows"], catalog)
        rows, revision = chara_boost.save(server.db, changes["rows"], changes["expected"])
    characters = [{"id": key, "name": character["name"]} for key, character in sorted(catalog.items())
                  if key > 0 and character_boost.available(character)]
    return dict(rows=rows, revision=revision, characters=characters, now=server_clock.unix_seconds())
