"""Provisional character synthesis rules, independent of inventory and storage."""

import copy
import math

from . import numeric_rules, training_cats
from .numeric_rules import MAX_CLIENT_INT as MAX_INT, single_precision


SALE_RATE = 0.5  # Project estimate, applied by MaterialList.CalcCompositionMoney.


def evolution_fee(stars):
    # MyPageUICharaEvolutionConfirm 读取进化前 Rarity.em_needmoneyev。
    # docs/BILIBILI.md P3 01:35、07:57，P4 03:46。其余档沿用项目费率。
    return {4: 30000, 5: 80000, 6: 300000}.get(stars, 100)


def same_form(target, material):
    # MaterialList.addToGraceNum (0x7517B0) compares the character ID.
    # A catalog correction can change both the display name and book number.
    return target["char_id"] == material["char_id"]


def awake_material_allowed(target, material, rules):
    target_id = target["char_id"]
    material_id = material["char_id"]
    if material_id == target_id:
        return same_form(target, material)
    # Original client protocol field `rarity_id` carries the star definition ID.
    star_id = target["param"].get("rarity_id")
    if type(star_id) is not int or not 0 <= star_id <= MAX_INT:
        raise ValueError("invalid target star definition id")
    game_star_id = star_id - 100 if star_id > 100 else star_id
    if 200000 <= material_id < 300000 and material_id - 200000 == target_id:
        return game_star_id <= 9999
    return any(item["chara_id"] == material_id and game_star_id <= item["rarity"]
               for item in rules["awakening_materials"])


def _awake_level(character):
    value = character.get("awake_param", {}).get("lv")
    if type(value) is not int or not 0 <= value <= 99:
        raise ValueError("invalid character awakening")
    return value


def training_rates(rules, rarity):
    # 原包 Rarity.CalcPowerUpExp 与 CalcCompositionMoney 分别按素材和底卡的 rarity_id 取值。
    if type(rarity) is not int or str(rarity) not in rules["training_percent"]:
        raise ValueError("missing training rates for rarity")
    exp, money = rules["training_percent"][str(rarity)]
    return (rules["material_base_experience"] * exp // 100,
            rules["powerup_money_per_material"] * money // 100)


def awakening_bonus(level, rules):
    # 项目拟定每 20 级降低一点，最少一点。递减依据 https://app.famitsu.com/20130419_154266/
    base = rules["awakening_attribute_per_level"]
    return sum(max(min(base, 1), base - i // 20) for i in range(level))


def inheritance_rate(rules, *, cat):
    return rules["cat_experience_rate" if cat else "material_experience_rate"]


def _material_exp(material, target, rules):
    cat = training_cats.base_experience(material["char_id"], material["param"])
    base = training_rates(rules, material["param"]["rarity_id"])[0] if cat is None else cat
    # Rarity.CalcPowerUpExp (0x6D6C70) 先截断累计经验乘积，再加基础值并计算同属性加成。
    rate = inheritance_rate(rules, cat=cat is not None)
    value = base + int(single_precision(single_precision(material["exp"]) * single_precision(rate)))
    if material["param"]["em_attribute"] == target["param"]["em_attribute"]:
        value = int(single_precision(single_precision(value) * 1.5))
    if value > MAX_INT:
        raise OverflowError("material experience exceeds client range")
    return value


def _apply_awakening(target, materials, rules, current, material_levels, updated):
    if any(not awake_material_allowed(target, material, rules) for material in materials):
        raise ValueError("invalid awakening material")
    maximum = rules["awakening_max_level"]
    if current >= maximum:
        raise ValueError("character awakening is at maximum")
    new_level = min(maximum, current + sum(level + 1 for level in material_levels))
    # docs/BILIBILI.md P3，氷七星町田辰五郎。只计已观察区间的增量，保留已有加护等加值。
    param = target["param"]
    measured = 0
    if param.get("model_id") == 7688 and param.get("rarity_id") == 7:
        measured = max(0, new_level - max(current, 74))
    gain = awakening_bonus(new_level - measured, rules) - awakening_bonus(current, rules)
    increases = dict(hp_up=gain + 85 * measured, atk_up=gain + 55 * measured, rec_up=gain + 4 * measured)
    if measured:
        increases["sp_up"] = measured
    for key, increase in increases.items():
        value = target["awake_param"].get(key)
        if type(value) is not int or not 0 <= value <= MAX_INT:
            raise ValueError("invalid awakening attribute")
        updated["awake_param"][key] = value + increase
        if updated["awake_param"][key] > MAX_INT:
            raise OverflowError("awakening attribute exceeds client range")
    updated["awake_param"]["lv"] = new_level
    updated["awake_param"]["lv_max"] = new_level >= maximum


def _slot_gain(materials):
    # Both screens call MaterialList.addToGraceNum (6.3.0 ARM64 0x751830–0x75183C).
    return sum(2 if material["grace_num"] > 0 else 1 for material in materials)


def _apply_grace(target, materials, capability, updated):
    if not materials:
        raise ValueError("opening a grace slot requires a duplicate")
    maximum = capability
    current_slots = target.get("grace_num")
    if (type(maximum) is not int or not 1 <= maximum <= 2 or type(current_slots) is not int
            or not 0 <= current_slots < maximum):
        raise ValueError("character grace capability unavailable or full")
    if any(type(m.get("grace_num")) is not int or m["grace_num"] < 0
           or type(m.get("isGraceSynthesis")) is not bool for m in materials):
        raise ValueError("invalid grace material")
    if any(m["grace_num"] == 0 and not m["isGraceSynthesis"] for m in materials):
        raise ValueError("character is not a grace material")
    updated["grace_num"] = min(maximum, current_slots + _slot_gain(materials))
    updated["param"]["em_grace_max"] = maximum


def calculate(target, materials, mode, rules, progression, *, capability, campaign_active, big_success=False):
    """Return a new character and its cost without modifying the owned instances."""
    if mode not in ("level", "awake", "grace"):
        raise ValueError("invalid synthesis mode")
    updated = copy.deepcopy(target)
    if mode == "level":
        maximum = target["param"]["em_maxlv"]
        if target["lv"] >= maximum:
            raise ValueError("character is at maximum level")
        gained = sum(_material_exp(material, target, rules) for material in materials)
        if big_success:
            gained = gained * 3 // 2
        experience = numeric_rules.add_total_experience(target["exp"], gained)
        updated["exp"] = experience
        updated["lv"] = numeric_rules.character_level_for_total_experience(
            experience, progression, maximum, table=numeric_rules.unit_table(target["param"]))
        _, fee = training_rates(rules, target["param"]["rarity_id"])
        # ARM64 0x751128–0x75113C 先截断单张价格，再乘张数。
        cost = int(fee * (1 + rules["powerup_level_cost_rate"] * (target["lv"] - 1))) * len(materials)
        if campaign_active:
            # 6.3.0 ARM64 0x75113C–0x7511A4 applies one sale to the whole batch.
            cost = math.ceil(single_precision(single_precision(cost) * single_precision(SALE_RATE)))
    else:
        current = _awake_level(target)
        material_levels = [_awake_level(material) for material in materials]
        cost_rate = target["awake_param"].get("cost")
        if type(cost_rate) is not int or not 0 <= cost_rate <= MAX_INT:
            raise ValueError("invalid awakening cost")
        cost = cost_rate * (current + sum(level + 1 for level in material_levels))
        # MyPageCharaAwake sends the full list even on grace_synth (0x54BC04).
        # addToGraceNum (0x7517B0) skips non-duplicates such as raccoons.
        duplicates = [m for m in materials if same_form(target, m)]
        if mode == "awake" or current < rules["awakening_max_level"]:
            _apply_awakening(target, materials, rules, current, material_levels, updated)
        elif len(duplicates) != len(materials):
            raise ValueError("only duplicates can open slots at maximum awakening")
        if mode == "awake":
            if capability and target["grace_num"] < capability:
                updated["grace_num"] = min(capability, target["grace_num"] + _slot_gain(duplicates))
        else:
            _apply_grace(target, duplicates, capability, updated)

    if cost > MAX_INT:
        raise OverflowError("synthesis cost exceeds client range")
    return updated, cost
