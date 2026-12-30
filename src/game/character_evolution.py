"""FC2 evolution pairs. Only explicit two-way links to the next star level are playable."""

# [形态记录](../../docs/FC2.md) 需核对两端的图鉴号、星级和模型，候选名称不能单独决定路线。

from collections import Counter
from functools import cache
from itertools import product

from database.evolution_materials import BY_NAME
from database import gift_store
from game import character_reference, grace
from game.character_sources import research_data

# Existing project rate. MyPageUICharaEvolutionConfirm reads Rarity.em_needmoneyev.
FEE = 100


@cache
def _pairs():
    rows = research_data.fc2

    # A spelling may also be the name of a different star level (No.575/576).
    def labels(row):
        names = {row["name"], row.get("alias"), *row.get("nameOptions", ())}
        return [(name, row.get("stars")) for name in names if name]

    counts = Counter(label for row in rows for label in labels(row))
    known = {label: row for row in rows if row["number"] and not row.get("ambiguous") and "model" in row and "stars" in row
             for label in labels(row) if counts[label] == 1}

    def identities(row):
        names = set(row.get("nameOptions", [row["name"]]))
        # accept the reviewed spelling only on the same FC2 endpoint.
        match = character_reference.records().get(row["model"])
        if (match and character_reference.reviewed(match) and int(match["previous_no"]) == row["number"]
                and match["previous_name"] in names and int(match["Rarity"]) == row["stars"]):
            names.add(match["Japanese"])
        pair = character_reference.shiny_pairs().get(row["model"])
        if pair:
            title, star, _ = character_reference.base_fields(pair[0])
            if (star or 1) == row["stars"]:
                names.add(title + "＋")
        return [(row["number"], row["model"], name, row["stars"]) for name in names]

    pairs = set()
    for row in rows:
        if not row.get("next") or "stars" not in row:
            continue
        target = known.get((row.get("next"), row["stars"] + 1))
        if target and known.get((target.get("previous"), row["stars"])) is row:
            pairs.update(product(identities(row), identities(target)))
    return pairs


def routes(catalog):
    """Resolve IDs in the active server catalog. Never assume an ID from a book number."""
    ids = {(row["collection_no"], row["model_id"], row["name"], row["star_level"]): key
           for key, row in (catalog or {}).items() if key > 0 and not row.get("resource_only")}
    return {ids[a]: ids[b] for a, b in _pairs() if a in ids and b in ids}


@cache
def _recipes():
    return {(row["number"], row["model"]): tuple(row["materials"]) for row in research_data.fc2
            if row.get("number") and row.get("model") and row.get("materials")
            and not row.get("ambiguous") and all(name in BY_NAME for name in row["materials"])}


def available(tx, user, catalog):
    """Only show resolved routes with a complete, published material recipe."""
    owned = tx.evolution_candidates(user)
    materials = {m["id"]: m for m in gift_store.materials(tx.definition_connection())}
    result = {}
    for src, dst in routes(catalog).items():
        if src not in owned or src in grace.FOX_IDS:
            continue
        source = catalog[src]
        names = _recipes().get((source["collection_no"], source["model_id"]))
        if not names:
            continue
        recipe = [materials.get(BY_NAME[name][0]) for name in names]
        if all(m and m["name"] == name for m, name in zip(recipe, names)):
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
