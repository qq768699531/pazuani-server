"""按当前公开武将的图鉴号、模型、名称和星级匹配进化路线。"""

from collections import Counter

from database import definitions, gift_store
from database.core import snapshot_reader
from game import grace

# Existing project rate. MyPageUICharaEvolutionConfirm reads Rarity.em_needmoneyev.
FEE = 100


def routes(db, catalog):
    """Resolve IDs in the active server catalog. Never assume an ID from a book number."""
    ids = {(row["collection_no"], row["model_id"], row["name"], row["star_level"]): key
           for key, row in (catalog or {}).items() if key > 0 and not row.get("resource_only")}
    return {ids[a]: ids[b] for a, b in definitions.evolution_routes(db) if a in ids and b in ids}


def available(tx, user, catalog):
    """Only show resolved routes with a complete, published material recipe."""
    owned = tx.evolution_candidates(user)
    conn = tx.definition_connection()
    reader = snapshot_reader(conn)
    materials = {m["id"]: m for m in gift_store.materials(conn)}
    recipes = definitions.evolution_recipes(reader)
    result = {}
    for src, dst in routes(reader, catalog).items():
        if src not in owned or src in grace.FOX_IDS:
            continue
        source = catalog[src]
        slots = recipes.get((source["collection_no"], source["model_id"]))
        if not slots:
            continue
        recipe = [materials.get(key) for key, _ in slots]
        if all(m and m["name"] == name for m, (_, name) in zip(recipe, slots)):
            result[src] = dst, recipe
    return result


def preview_materials(tx, user, source, recipe):
    # Android counts repeated IDs itself and compares that count to each slot's num.
    rows = []
    for m in recipe:
        held = tx.evolution_item_details(user, m["id"])
        rows.append(dict(item_type=2, item_id=m["id"], icon_id=m["icon"], num=held[0] if held else 0,
                         need_awake=0, awake=0, sn=-1, level=0, level_max=False, is_equip=False,
                         attribute=source["param"]["em_attribute"], name=m["name"], text=m["description"]))
    return rows


def consume(tx, user, recipe, materials):
    counts = Counter(m["id"] for m in recipe)
    for item in materials:
        if (not isinstance(item, dict) or set(item) != {"item_type", "item_id", "item_sn"}
                or any(type(v) is not int for v in item.values())
                or item["item_type"] != 2 or item["item_sn"] != -1):
            raise ValueError("wrong evolution material")
    if Counter(m["item_id"] for m in materials) != counts:
        raise LookupError("wrong evolution recipe")
    for m in {row["id"]: row for row in recipe}.values():
        key = m["id"]
        held = tx.evolution_item_details(user, key)
        if (not held or held[0] < counts[key] or
                gift_store.material_conflicts(held[1:], [m[k] for k in gift_store.MATERIAL[1:]])):
            raise LookupError("missing or mismatched evolution material")
        tx.deduct_evolution_items(user, key, counts[key])


def awakening(source, target, level, rules):
    """FC2 覚醒合成. Attribute gains use the server's provisional synthesis rate."""
    maximum = rules["awakening_max_level"]
    if type(level) is not int or not 0 <= level <= maximum:
        raise ValueError("invalid evolution awakening")
    stars = source["star_level"]
    if stars <= 4:
        retained = level // 3
    elif stars == 5:
        retained = max(1, level // 2) if level else 0
    elif stars == 6:
        retained = max(1, level * 3 // 4) if level else 0
    else:
        raise ValueError("unsupported evolution")
    awake = dict(target["awake_param"])
    for field in ("hp_up", "atk_up", "rec_up"):
        value = awake[field] + (retained - awake["lv"]) * rules["awakening_attribute_per_level"]
        if not 0 <= value < 2**31:
            raise ValueError("invalid evolution attribute")
        awake[field] = value
    awake.update(lv=retained, lv_max=retained >= maximum)
    return awake
