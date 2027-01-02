"""按当前公开武将的图鉴号、模型、名称和星级匹配进化路线。"""

from collections import Counter

from database import definitions, gift_store
from game import (
    character_definitions, character_growth, character_inventory, character_synthesis, gifts, grace,
    puzzle_rules, wallet,
)
from game.domain.synthesis import awakening_bonus, evolution_fee
from game.request_fields import array, number


def routes(db, catalog):
    """Resolve IDs in the active server catalog. Never assume an ID from a book number."""
    ids = {(row["collection_no"], row["model_id"], row["name"], row["star_level"]): key
           for key, row in (catalog or {}).items() if key > 0 and not row.get("resource_only")}
    return {ids[a]: ids[b] for a, b in definitions.evolution_routes(db) if a in ids and b in ids}


def available(tx, user, catalog):
    """Only show resolved routes with a complete, published material recipe."""
    owned = tx.stock_ids(user)
    materials = {m["id"]: m for m in gift_store.materials(tx)}
    recipes = definitions.evolution_recipes(tx)
    result = {}
    for src, dst in routes(tx, catalog).items():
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
                gifts.material_conflicts(held[1:], [m[k] for k in gift_store.MATERIAL[1:]])):
            raise LookupError("missing or mismatched evolution material")
        tx.deduct_evolution_items(user, key, counts[key])


def awakening(source, target, level, rules):
    """武将长图给出扣减比例，保留值向下取整。"""
    maximum = rules["awakening_max_level"]
    if type(level) is not int or not 0 <= level <= maximum:
        raise ValueError("invalid evolution awakening")
    stars = source["star_level"]
    if 1 <= stars <= 4:
        retained = level // 4
    elif stars == 5:
        retained = level // 2
    elif stars == 6:
        # docs/BILIBILI.md P2 +78 → +58，P3 +99 → +74。
        retained = level * 3 // 4
    else:
        raise ValueError("unsupported evolution")
    awake = dict(target["awake_param"])
    bonus = awakening_bonus(retained, rules) - awakening_bonus(awake["lv"], rules)
    for field in ("hp_up", "atk_up", "rec_up"):
        value = awake[field] + bonus
        if not 0 <= value < 2**31:
            raise ValueError("invalid evolution attribute")
        awake[field] = value
    awake.update(lv=retained, lv_max=retained >= maximum)
    return awake


def preview(tx, user, catalog, data):
    src = number(data, "em_id")
    dst, recipe = available(tx, user, catalog)[src]
    row = catalog[src]
    rules = character_synthesis.load_rules(tx)
    awake = awakening(row, catalog[dst], number(data, "awake_lv"), rules)
    materials = preview_materials(tx, user, row, recipe)
    param = dict(catalog[dst]["param"])
    param.update(character_growth.player_rates(param))
    _, previous = character_inventory.inventory_capacity(tx, user, dst)
    return dict(evo_chara_id=dst, material_array=materials, first_flag=previous is None,
                look_flag=True, chara_param=param, awake_param=awake, get_grace_num=0)


def evolve(tx, user, catalog, data):
    src = number(data, "src_id")
    # Match sales and synthesis: reserve this save before locking the source and recipe items.
    if not tx.save_exists(user):
        raise LookupError("player save unavailable")
    dst, recipe = available(tx, user, catalog)[src]
    row = catalog[src]
    rules = character_synthesis.load_rules(tx)
    if number(data, "dst_id") != dst:
        raise ValueError("wrong evolution target")
    source_sn = number(data, "src_sn")
    unit = character_inventory.stock_instance(tx, user, src, source_sn)
    if not unit:
        raise LookupError("unavailable source")
    # MyPageCharaEvolution 0x553250–0x553284, 0x55340C–0x553430.
    if unit["grace_num"] or unit["grace"]:
        maximum = tx.grace_capability(dst)
        if (catalog[dst]["param"]["grace_slot_get_list_id"] != -1 or not maximum
                or not len(unit["grace"]) <= unit["grace_num"] <= maximum):
            raise LookupError("evolution would lose existing grace")
    if unit["lv"] != row["param"]["em_maxlv"]:
        raise ValueError("evolution requires maximum level")
    awake = awakening(row, catalog[dst], unit["awake_param"]["lv"], rules)
    consume(tx, user, recipe, array(data, "material_array"))
    balance = wallet.change(tx, user, money=-evolution_fee(row["star_level"]))
    tx.delete_character(user, src, source_sn)
    evolved = character_inventory.GrantBatch(tx, user, catalog).grant(dst, level=1)
    evolved["favorites"] = unit["favorites"]
    evolved["grace_num"] = unit["grace_num"]
    evolved["grace"] = unit["grace"]
    character_definitions.project_awake_model(awake, catalog[dst])
    evolved["awake_param"] = awake
    evolved["skill"] = puzzle_rules.active_skills(evolved["param"], awake["lv"])
    tx.update_character(user, dst, evolved["serial_no"], character_inventory.encode_character(evolved))
    if tx.in_formation(user, src, source_sn):
        character_inventory.replace_formation_member(tx, user, catalog, (src, source_sn), (dst, evolved["serial_no"]))
    return balance["money"]
