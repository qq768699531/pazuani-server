"""Domain-specific validators and calculators for editable provisional game rules."""

import struct
from bisect import bisect_right
from collections.abc import Mapping
from functools import lru_cache
from types import MappingProxyType

from . import training_cats
from .experience import ExperienceCurve


MIN_CLIENT_INT = -(2 ** 31)
MAX_CLIENT_INT = 2 ** 31 - 1


def single_precision(value):
    # Unity 使用 System.Single，每个中间结果都要按客户端计算顺序舍入。
    return struct.unpack("<f", struct.pack("<f", value))[0]


def is_client_int(value, minimum=0):
    return type(value) is int and minimum <= value <= MAX_CLIENT_INT


def index_definitions(rows, key, kind):
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{kind} definitions must be a nonempty list")
    result = {}
    for row in rows:
        if (not isinstance(row, dict) or not is_client_int(row.get(key)) or row[key] in result):
            raise ValueError(f"invalid {kind} definition")
        result[row[key]] = row
    return result


def validate_search(search, page):
    if (not isinstance(search, str) or len(search) > 100
            or type(page) is not int or not 1 <= page <= 2 ** 31):
        raise ValueError("invalid search or page")


def _keys(value, expected, label):
    if not isinstance(value, Mapping) or set(value) != set(expected):
        raise ValueError("invalid " + label)


def _integer(value, label, *, minimum=0, maximum=MAX_CLIENT_INT):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("invalid " + label)


def _number(value, label, *, minimum=0, maximum=MAX_CLIENT_INT):
    if type(value) not in (int, float) or not minimum <= value <= maximum:
        raise ValueError("invalid " + label)


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _validate_experience_formula(formula, label):
    _keys(formula, ("base", "linear", "quadratic", "late_quadratic", "taper"), label)
    _integer(formula["base"], label + ".base", minimum=1)
    _integer(formula["linear"], label + ".linear")
    _integer(formula["quadratic"], label + ".quadratic")
    _integer(formula["late_quadratic"], label + ".late_quadratic")
    _integer(formula["taper"], label + ".taper", maximum=formula["late_quadratic"])


def commander_cumulative_experience_for_level(level, formula):
    if type(level) is not int or level < 1:
        raise ValueError("invalid commander level")
    _validate_experience_formula(formula, "commander experience formula")
    if level - 1 > MAX_CLIENT_INT // formula["base"]:
        raise OverflowError("cumulative commander experience exceeds client range")
    total = ExperienceCurve(**formula).threshold(level)
    if total > MAX_CLIENT_INT:
        raise OverflowError("cumulative commander experience exceeds client range")
    return total


def commander_level_for_total_experience(total_experience, formula):
    if type(total_experience) is not int or not 0 <= total_experience <= MAX_CLIENT_INT:
        raise ValueError("invalid total commander experience")
    _validate_experience_formula(formula, "commander experience formula")
    return ExperienceCurve(**formula).level_for(total_experience)


def add_total_experience(total_experience, amount):
    if (type(total_experience) is not int or not 0 <= total_experience <= MAX_CLIENT_INT
            or type(amount) is not int or amount < 0):
        raise ValueError("invalid experience award")
    result = total_experience + amount
    if result > MAX_CLIENT_INT:
        raise OverflowError("total experience exceeds client range")
    return result


def _validate_initial_experience(data, owner):
    _integer(data["initial_level"], "initial " + owner + " level", minimum=1)
    level = commander_level_for_total_experience(data["initial_total_experience"], data["experience_formula"])
    if level != data["initial_level"]:
        raise ValueError("initial " + owner + " experience does not match level")


def _validate_commander_progression(data):
    _keys(data, ("initial_level", "initial_total_experience", "experience_formula",
                 "max_team_cost", "max_friends"), "commander progression")
    _validate_initial_experience(data, "commander")
    for key, label in (("max_team_cost", "commander team cost"), ("max_friends", "commander friend limit")):
        growth = data[key]
        fields = ("base", "per_level", "cap")
        if key == "max_team_cost":
            fields += ("interval",)
        _keys(growth, fields, label)
        if key == "max_team_cost":
            _integer(growth["interval"], label + ".interval", minimum=1)
        _integer(growth["base"], label + ".base", minimum=1)
        _integer(growth["per_level"], label + ".per_level")
        _integer(growth["cap"], label + ".cap", minimum=growth["base"])


def character_table(rarity):
    # 原包 CharacterLvupResponse.getExp (0x6D6CD0) 先按 rarity_id 查 em_uptableid。
    # [原图及缺口](../../../docs/CHARACTER_XP.md) 低星与强化猫暂共用第一张表。
    return int(5 <= rarity < training_cats.RARITY_OFFSET)


def unit_table(param):
    if training_cats.base_experience(param["em_id"], param) is not None:
        return 0
    return character_table(param["rarity_id"])


def _validate_character_progression(data):
    _keys(data, ("initial_level", "initial_total_experience", "experience_tables", "breakthrough"),
          "character progression")
    _keys(data["experience_tables"], ("0", "1"), "character experience tables")
    _integer(data["initial_level"], "initial level", minimum=1, maximum=1)
    _integer(data["initial_total_experience"], "initial experience", maximum=0)
    for points in data["experience_tables"].values():
        if not isinstance(points, Mapping) or "1" not in points or len(points) < 2:
            raise ValueError("missing character experience samples")
        previous = 0
        for key, amount in sorted(points.items(), key=lambda pair: int(pair[0])):
            if str(int(key)) != key or not 1 <= int(key) <= 10000:
                raise ValueError("invalid character experience level")
            _integer(amount, "level experience", minimum=previous + 1)
            previous = amount
    breakthrough = data["breakthrough"]
    _keys(breakthrough, ("max_tier", "level_cap_increase_per_tier"), "character breakthrough")
    _integer(breakthrough["max_tier"], "character breakthrough max tier", minimum=1, maximum=1000)
    _integer(breakthrough["level_cap_increase_per_tier"], "character level increase per breakthrough")


def character_max_level(progression, em_maxlv, breakthrough_tier=0):
    _validate_character_progression(progression)
    breakthrough = progression["breakthrough"]
    _integer(em_maxlv, "character em_maxlv", minimum=1)
    if (type(breakthrough_tier) is not int
            or not 0 <= breakthrough_tier <= breakthrough["max_tier"]):
        raise ValueError("invalid character breakthrough tier")
    maximum_level = em_maxlv + breakthrough_tier * breakthrough["level_cap_increase_per_tier"]
    if maximum_level > MAX_CLIENT_INT:
        raise OverflowError("character level cap exceeds client range")
    return maximum_level


def validate_character_level(level, progression, em_maxlv, breakthrough_tier=0):
    max_level = character_max_level(progression, em_maxlv, breakthrough_tier)
    if type(level) is not int or not 1 <= level <= max_level:
        raise ValueError("character level is outside its em_maxlv")
    return level


@lru_cache(maxsize=64)
def _thresholds(points, maximum):
    # 在相邻的单级经验记录间线性插值，最后一段延续斜率。正数四舍五入。
    totals = [0]
    index = 1
    for level in range(1, maximum):
        if level > points[index][0] and index + 1 < len(points):
            index += 1
        start, a = points[index - 1]
        end, b = points[index]
        gain = a + ((level - start) * (b - a) + (end - start) // 2) // (end - start)
        totals.append(add_total_experience(totals[-1], gain))
    return tuple(totals)


def character_thresholds(progression, maximum, table):
    _integer(maximum, "experience table length", minimum=1, maximum=10001)
    points = progression["experience_tables"][str(table)]
    return _thresholds(tuple(sorted((int(k), v) for k, v in points.items())), maximum)


def character_cumulative_experience_for_level(level, progression, em_maxlv,
                                              breakthrough_tier=0, *, table=0):
    validate_character_level(level, progression, em_maxlv, breakthrough_tier)
    return character_thresholds(progression, level, table)[-1]


def character_level_for_total_experience(total_experience, progression,
                                         em_maxlv, breakthrough_tier=0, *, table=0):
    _integer(total_experience, "character total experience")
    maximum = character_max_level(progression, em_maxlv, breakthrough_tier)
    return bisect_right(character_thresholds(progression, maximum, table), total_experience)


def _validate_recovery(data):
    _keys(data, ("initial_stamina", "initial_bp", "stamina_cap_formula",
                 "stamina_seconds_per_point", "bp_cap", "bp_seconds_per_point",
                 "stamina_costs", "bp_costs"), "recovery rules")
    _integer(data["initial_stamina"], "initial stamina")
    _integer(data["initial_bp"], "initial BP")
    stamina = data["stamina_cap_formula"]
    _keys(stamina, ("base", "levels_per_step", "points_per_step"), "stamina cap formula")
    _integer(stamina["base"], "stamina cap base", minimum=1)
    _integer(stamina["levels_per_step"], "commander levels per stamina step", minimum=1)
    _integer(stamina["points_per_step"], "stamina points per step", minimum=1)
    _integer(data["stamina_seconds_per_point"], "stamina recovery interval",
             minimum=1, maximum=3600)
    _integer(data["bp_cap"], "BP cap", minimum=1)
    if data["bp_cap"] != 3:
        raise ValueError("BP cap must remain fixed at three")
    _integer(data["bp_seconds_per_point"], "BP recovery interval",
             minimum=1, maximum=3600)
    if 3600 % data["stamina_seconds_per_point"] or 3600 % data["bp_seconds_per_point"]:
        raise ValueError("recovery intervals must divide one hour")
    if data["initial_stamina"] > stamina_cap_for_commander_level(1, data):
        raise ValueError("initial stamina exceeds level-one cap")
    if data["initial_bp"] > data["bp_cap"]:
        raise ValueError("initial recovery resources exceed their level-one caps")
    for name in ("stamina_costs", "bp_costs"):
        costs = data[name]
        if not isinstance(costs, Mapping) or not costs:
            raise ValueError("invalid " + name)
        for mode, value in costs.items():
            if not isinstance(mode, str) or not mode:
                raise ValueError("invalid recovery mode")
            _integer(value, name + "." + mode, minimum=1)


def stamina_cap_for_commander_level(commander_level, recovery_rules):
    if type(commander_level) is not int or commander_level < 1:
        raise ValueError("invalid commander level for stamina cap")
    formula = recovery_rules["stamina_cap_formula"]
    # docs/VIDEO_923.md：100 级重新计步，200 级后首次加点在 203 级。
    interval = formula["levels_per_step"]
    steps = ((min(commander_level, 100) - 1) // interval
             + max(0, min(commander_level, 200) - 100) // interval
             + max(0, commander_level - 199) // 4)
    cap = formula["base"] + formula["points_per_step"] * steps
    if cap > MAX_CLIENT_INT:
        raise OverflowError("stamina cap exceeds client range")
    return cap


def _validate_reward(reward, label):
    _keys(reward, ("money", "anitama", "experience"), label)
    for name, value in reward.items():
        _integer(value, label + "." + name)


def _validate_rewards(rewards, label, expected):
    _keys(rewards, expected, label)
    for name, reward in rewards.items():
        _validate_reward(reward, label + "." + name)


def _validate_mission_rewards(data):
    mission = data["mission_rewards"]
    _keys(mission, ("win", "loss"), "mission rewards")
    _validate_rewards(mission["win"], "mission win rewards", ("first_clear", "repeat"))
    _validate_reward(mission["loss"], "mission loss reward")
    overrides = data["mission_overrides"]
    if not isinstance(overrides, Mapping):
        raise ValueError("invalid mission reward overrides")
    for stage, rewards in overrides.items():
        if not isinstance(stage, str) or not stage:
            raise ValueError("invalid mission reward key")
        _keys(rewards, ("win", "loss"), "mission reward override")
        _validate_rewards(rewards["win"], "mission win override", ("first_clear", "repeat"))
        _validate_reward(rewards["loss"], "mission loss override")


def _validate_economy_rewards(data):
    _keys(data, ("initial_money", "initial_anitama", "mission_rewards",
                 "mission_overrides", "material_sale_unit_prices", "restaurant", "gacha"),
          "economy and rewards")
    _integer(data["initial_money"], "initial money")
    _integer(data["initial_anitama"], "initial anitama")
    _validate_mission_rewards(data)
    prices = data["material_sale_unit_prices"]
    if not isinstance(prices, Mapping):
        raise ValueError("invalid material sale prices")
    for category, price in prices.items():
        if not isinstance(category, str) or not category:
            raise ValueError("invalid material sale category")
        _keys(price, ("money", "anitama"), "material sale price")
        _integer(price["money"], "material sale money")
        _integer(price["anitama"], "material sale anitama")
    restaurant = data["restaurant"]
    _keys(restaurant, ("odango_money_price", "fullness_gains", "gauge_thresholds"),
          "restaurant rules")
    _integer(restaurant["odango_money_price"], "restaurant price", minimum=1)
    gains = restaurant["fullness_gains"]
    if not isinstance(gains, (list, tuple)) or len(gains) != 5:
        raise ValueError("invalid restaurant fullness gains")
    for value in gains:
        _number(value, "restaurant fullness gain", maximum=1)
    thresholds = restaurant["gauge_thresholds"]
    if (not isinstance(thresholds, (list, tuple)) or len(thresholds) != 6
            or any(type(value) is not int or not 0 <= value <= 100 for value in thresholds)
            or any(thresholds[index] <= thresholds[index + 1]
                   for index in range(len(thresholds) - 1))):
        raise ValueError("invalid restaurant gauge thresholds")
    gacha = data["gacha"]
    _keys(gacha, ("friend_draw_money_cost", "friend_draw_counts"), "gacha rules")
    _integer(gacha["friend_draw_money_cost"], "friend draw cost")
    counts = gacha["friend_draw_counts"]
    if (not isinstance(counts, (list, tuple)) or not counts
            or any(type(value) is not int or value < 1 for value in counts)
            or len(counts) != len(set(counts))):
        raise ValueError("invalid friend draw counts")


def _validate_home_menu(data):
    _keys(data, ("initial_display_name", "initial_settings"), "home menu")
    validate_display_name(data["initial_display_name"])
    validate_home_settings(data["initial_settings"])


def validate_display_name(name):
    if (not isinstance(name, str) or not name.strip() or len(name.encode("utf-8")) > 256
            or any(ord(char) < 32 for char in name)):
        raise ValueError("invalid display name")


def validate_home_settings(settings):
    _keys(settings, ("msn", "neko", "bgno", "fpno", "reduced_flag"), "home settings")
    _integer(settings["msn"], "home mission display number")
    _integer(settings["bgno"], "home background", maximum=9)
    for key in ("neko", "fpno", "reduced_flag"):
        _integer(settings[key], "home " + key, maximum=1)
