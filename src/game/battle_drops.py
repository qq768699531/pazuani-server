"""Ordinary battle drops are rolled with the sequence and granted on clear."""
# 原服 FAQ 证实普通合战能掉进化素材。早期玩家记录支持掉落种类，不证明各关的精确概率。
# [资料来源](../../docs/SOURCES.md#战斗与结算)

import secrets

from database import gift_store
from game import character_inventory, gacha, gifts, server_clock
from game.domain.numeric_rules import is_client_int

BIG_BOSS_TICKET = 10
BIG_BOSS_TICKET_ICON = 54
ANITAMA_ICON = 183


DARUMA_N, DARUMA_R, DARUMA_SR = 1, 2, 3
DARUMA = (DARUMA_N, DARUMA_R, DARUMA_SR)
MAX_DROPS = 10  # GlobalWork.ResultData.AddItem in Android 6.3.0
DROP_KEYS = ({"wave", "slot", "char_id", "chance"}, {"wave", "slot", "material_id", "chance"})
# GameCockpit ordinary AddItem(type, itemNo, -1, -1) branches.
EVO_ICONS = frozenset((*range(5, 45), *range(66, 139), *range(148, 180),
                       *range(184, 189), 190, *range(201, 208)))


def _daruma(catalog, key):
    unit = catalog.get(key)
    if gifts.available(key, unit) and is_client_int(unit.get("star_level"), 1):
        stars = unit["star_level"]
        return DARUMA_N if stars <= 3 else DARUMA_R if stars == 4 else DARUMA_SR
    return None


def validate(row, catalog):
    drops = row.get("drops", [])
    if not isinstance(drops, list) or len(drops) > MAX_DROPS:
        raise ValueError("invalid battle drop list")
    positions = set()
    for drop in drops:
        if (not isinstance(drop, dict) or set(drop) not in DROP_KEYS
                or not all(type(value) is int for value in drop.values())
                or not 1 <= drop["wave"] <= len(row["enemies"])
                or not 0 <= drop["slot"] <= len(row["enemies"][drop["wave"] - 1].get("companions", []))
                or (drop["wave"], drop["slot"]) in positions or not 0 <= drop["chance"] <= 100):
            raise ValueError("invalid battle drop")
        if "char_id" in drop:
            char = drop["char_id"]
            if not is_client_int(char, 1) or _daruma(catalog, char) is None:
                raise ValueError("unknown battle character")
        elif not is_client_int(drop["material_id"], 1):
            raise ValueError("unknown battle reward")
        positions.add((drop["wave"], drop["slot"]))


def rate(row, wave, *, material=False):
    key = "material_id" if material else "char_id"
    # One preview field per kind and wave. Show the chance of at least one hit.
    misses = total = 1
    for drop in row.get("drops", []):
        if drop["wave"] == wave and (key in drop or material and "currency" in drop):
            misses *= 100 - drop["chance"]
            total *= 100
    return (total - misses) / total


def _materials(tx):
    try:
        return gifts.material_map(gift_store.materials(tx))
    except ValueError as exc:
        raise LookupError("invalid evolution materials") from exc


def _icon(materials, key):
    if key not in materials or materials[key][1] not in EVO_ICONS:
        raise LookupError("missing battle material or invalid icon")
    return materials[key][1]


def material_bonus(tx, key):
    """Lock the same ID and icon as an in-battle drop without assigning an enemy slot."""
    return dict(id=key, icon=_icon(_materials(tx), key))


def validate_materials(tx, rows):
    keys = {drop["material_id"] for row in rows for drop in row["drops"] if "material_id" in drop}
    if keys:
        materials = _materials(tx)
        for key in keys:
            _icon(materials, key)


def apply_rates(row, rates):
    # Apply the same integer percentage to preview and the persisted roll.
    drops = []
    for drop in row.get("drops", []):
        kind = "daruma" if "char_id" in drop else "material"
        kind = drop.get("currency", kind)
        chance = min(100, drop["chance"] * rates.get(kind, 10000) // 10000)
        drops.append(dict(drop, chance=chance))
    return dict(row, drops=drops)


def prepare(tx, user, row, sequence, catalog, *, rates=None):
    key = f"battle.rolls.{row['area_id']}"
    rolls = tx.snapshot(user, key) or {}
    drops = row.get("drops", [])
    materials = _materials(tx) if any("material_id" in d for d in drops) else {}
    for drop in drops:
        if drop.get("currency") == "ticket":
            item = dict(type=BIG_BOSS_TICKET_ICON, slot=drop["slot"])
        elif drop.get("currency") == "orb":
            # GameCockpit 0x7B3E50 accumulates DropInfo.val2.
            item = dict(type=ANITAMA_ICON, slot=drop["slot"], val1=0, val2=1 + (rates or {}).get("orb_count", 0))
        elif "char_id" in drop:
            char = drop["char_id"]
            item = dict(type=_daruma(catalog, char), slot=drop["slot"], val1=char, val2=1)
        else:
            material = drop["material_id"]
            item = dict(type=_icon(materials, material), slot=drop["slot"], val1=material, val2=-1)
        # GameCockpit 0x7B38CC matches DropInfo.slot to the defeated enemy.
        index = f"{drop['wave']}.{drop['slot']}"
        if index not in rolls:
            rolls[index] = secrets.randbelow(100)
        if rolls[index] < drop["chance"]:
            if "char_id" in drop and rates:
                # 转换只替换已命中的掉落。共用原场次抽签记录，重试不连锁升级。
                prefix = f"convert{char}_"
                choices = [(chance, int(key[len(prefix):])) for key, chance in rates.items()
                           if key.startswith(prefix)]
                if choices:
                    chance, target = max(choices)
                    token = "convert." + index
                    if token not in rolls:
                        rolls[token] = secrets.randbelow(100)
                    if rolls[token] < chance:
                        icon = _daruma(catalog, target)
                        if icon is None:
                            raise LookupError("unavailable converted drop")
                        item.update(type=icon, val1=target)
            wave = sequence["battle_sequence"][drop["wave"] - 1]
            wave["drop_array"].append(item)
    if rolls:
        tx.store(user, key, rolls)


def add_raid_ticket(sequence):
    # GameCockpit 0x7B3D8C counts type 54 once without reading a quantity.
    # Keep any existing animation first when two drops share the final enemy.
    sequence["battle_sequence"][-1]["drop_array"].append(dict(type=BIG_BOSS_TICKET_ICON, slot=0))


def debit(tx, user, area):
    # A different area's sequence must not provide a free reroll.
    tx.store(user, f"battle.rolls.{area}", None)


def check_capacity(tx, user, sequence, catalog, *, bonus_material=None):
    drops = [d for wave in sequence["battle_sequence"] for d in wave["drop_array"]]
    needs_items = bonus_material is not None or any(d["type"] not in (*DARUMA, BIG_BOSS_TICKET_ICON, ANITAMA_ICON) for d in drops)
    materials = _materials(tx) if needs_items else {}
    rewards = []
    items = {}
    for drop in drops:
        if drop["type"] == BIG_BOSS_TICKET_ICON:
            items = gift_store.items(tx)
            props = items.get(BIG_BOSS_TICKET)
            if not props or props[0] != BIG_BOSS_TICKET or props[-1] != BIG_BOSS_TICKET_ICON:
                raise LookupError("missing raid ticket definition")
            rewards.append(dict(kind="item", id=BIG_BOSS_TICKET, amount=1))
            continue
        if drop["type"] == ANITAMA_ICON:
            if not is_client_int(drop.get("val2"), 1):
                raise LookupError("invalid orb amount")
            rewards.append(dict(kind="anitama", id=0, amount=drop["val2"]))
            continue
        key = drop["val1"]
        if drop["type"] in DARUMA:
            if _daruma(catalog, key) != drop["type"]:
                raise LookupError("unavailable battle reward")
            rewards.append(dict(kind="character", id=key, amount=1, level=drop["val2"]))
        elif _icon(materials, key) == drop["type"]:
            rewards.append(dict(kind="material", id=key, amount=1))
        else:
            raise LookupError("battle material icon changed")
    if bonus_material is not None:
        key = bonus_material["id"]
        if _icon(materials, key) != bonus_material["icon"]:
            raise LookupError("first-clear material icon changed")
        rewards.append(dict(kind="material", id=key, amount=1))
    try:
        if rewards and not gifts.fits(tx, user, rewards, items, materials):
            raise LookupError("insufficient room for battle drops")
    except ValueError as exc:
        raise LookupError("conflicting battle material definition") from exc
    return rewards, materials, items


def grant(tx, user, sequence, catalog, *, apply_settings=False, bonus_material=None):
    rewards, materials, definitions = check_capacity(tx, user, sequence, catalog, bonus_material=bonus_material)
    batch = character_inventory.GrantBatch(tx, user, catalog)
    units, items = [], []
    for reward in rewards:
        key = reward["id"]
        if reward["kind"] == "character":
            unit = batch.grant(key, level=reward["level"])
            if apply_settings:
                gacha.apply_stock_settings(tx, user, unit, catalog)
            # MyPageResult renders the consumed unit with its auto-processing flag.
            units.append(unit)
        elif reward["kind"] == "item":
            gifts.grant_item(tx, user, key, reward["amount"], definitions[key])
        else:
            gifts.grant(tx, user, reward, batch, definitions, materials, server_clock.unix_seconds())
            if reward["kind"] == "anitama":
                continue
            category, icon, price, _, name, description = materials[key]
            items.append(dict(ctgry_id=category, icon_id=icon, price=price, evolveitem_name=name,
                              evolveitem_message=description, got_flag=True))
    return units, items
