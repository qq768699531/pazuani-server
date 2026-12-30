"""Management forms for gift campaigns and timed character bonuses."""

from game import character_boost, gifts as gift_rules, server_clock


def gifts(server, changes=None):
    catalog = server.character_catalog or {}
    version, items, rows, materials = gift_rules.configuration(server.db, catalog, changes)
    return dict(revision=version, rows=rows, materials=materials,
                items=[dict(id=k, name=v[1], detail=f"使用类型 {v[0]}") for k, v in items.items()],
                characters=[dict(id=k, name=v["name"], detail=f"最高等级 {v['param']['em_maxlv']}")
                            for k, v in catalog.items() if gift_rules.available(k, v)])


def boosts(server, changes=None):
    catalog = server.character_catalog
    rows, revision = character_boost.configuration(server.db, catalog, changes)
    characters = [{"id": key, "name": character["name"]} for key, character in sorted(catalog.items())
                  if key > 0 and character_boost.available(character)]
    return dict(rows=rows, revision=revision, characters=characters, now=server_clock.unix_seconds())
