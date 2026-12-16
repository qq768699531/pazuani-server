"""Domain-specific loaders and calculators for editable provisional game rules."""

import json
import math
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType


MAX_CLIENT_INT = 2 ** 31 - 1
CONFIG_DIR = Path(__file__).parent


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key in numeric configuration")
        result[key] = value
    return result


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


def _load(path, validator):
    with open(path, encoding="utf-8") as file:
        data = json.load(file, object_pairs_hook=_unique_object)
    validator(data)
    return _freeze(data)


def _validate_experience_formula(formula, label):
    _keys(formula, ("base", "linear", "quadratic"), label)
    _integer(formula["base"], label + ".base", minimum=1)
    _integer(formula["linear"], label + ".linear")
    _integer(formula["quadratic"], label + ".quadratic")


def commander_experience_required(level, formula):
    if type(level) is not int or level < 1:
        raise ValueError("invalid commander level")
    _validate_experience_formula(formula, "commander experience formula")
    offset = level - 1
    quadratic = formula["quadratic"]
    if quadratic and offset > math.isqrt(MAX_CLIENT_INT // quadratic):
        raise OverflowError("commander level experience exceeds client range")
    quadratic_cost = quadratic * offset * offset
    remaining = MAX_CLIENT_INT - formula["base"] - quadratic_cost
    linear = formula["linear"]
    if remaining < 0 or linear and offset > remaining // linear:
        raise OverflowError("commander level experience exceeds client range")
    return formula["base"] + linear * offset + quadratic_cost


def _cumulative_experience(level, formula):
    completed_levels = level - 1
    if completed_levels > MAX_CLIENT_INT // formula["base"]:
        return MAX_CLIENT_INT + 1
    return (formula["base"] * completed_levels
            + formula["linear"] * completed_levels * (completed_levels - 1) // 2
            + formula["quadratic"] * completed_levels * (completed_levels - 1)
            * (2 * completed_levels - 1) // 6)


def commander_cumulative_experience_for_level(level, formula):
    if type(level) is not int or level < 1:
        raise ValueError("invalid commander level")
    _validate_experience_formula(formula, "commander experience formula")
    total = _cumulative_experience(level, formula)
    if total > MAX_CLIENT_INT:
        raise OverflowError("cumulative commander experience exceeds client range")
    return total


def commander_level_for_total_experience(total_experience, formula):
    if type(total_experience) is not int or not 0 <= total_experience <= MAX_CLIENT_INT:
        raise ValueError("invalid total commander experience")
    _validate_experience_formula(formula, "commander experience formula")
    low, high = 1, total_experience + 2
    while low + 1 < high:
        middle = (low + high) // 2
        if _cumulative_experience(middle, formula) <= total_experience:
            low = middle
        else:
            high = middle
    return low


def add_total_experience(total_experience, amount):
    if (type(total_experience) is not int or not 0 <= total_experience <= MAX_CLIENT_INT
            or type(amount) is not int or amount < 0):
        raise ValueError("invalid experience award")
    result = total_experience + amount
    if result > MAX_CLIENT_INT:
        raise OverflowError("total experience exceeds client range")
    return result


def _validate_level_growth(value, label, *, per_level_key, cap_key):
    _keys(value, ("base", per_level_key, cap_key), label)
    _integer(value["base"], label + ".base", minimum=1)
    _integer(value[per_level_key], label + "." + per_level_key)
    _integer(value[cap_key], label + "." + cap_key, minimum=value["base"])


def _validate_commander_progression(data):
    _keys(data, ("initial_level", "initial_total_experience", "experience_formula",
                 "max_team_cost", "max_friends"), "commander progression")
    _integer(data["initial_level"], "initial commander level", minimum=1)
    _integer(data["initial_total_experience"], "initial commander experience")
    _validate_experience_formula(data["experience_formula"], "commander experience formula")
    if commander_level_for_total_experience(
            data["initial_total_experience"], data["experience_formula"]) != data["initial_level"]:
        raise ValueError("initial commander experience does not match level")
    _validate_level_growth(data["max_team_cost"], "commander team cost",
                           per_level_key="per_level", cap_key="cap")
    _validate_level_growth(data["max_friends"], "commander friend limit",
                           per_level_key="per_level", cap_key="cap")


def load_commander_progression(path=None):
    return _load(path or CONFIG_DIR / "commander_progression.json",
                 _validate_commander_progression)


def _validate_linear_formula(formula, label, step, *, minimum):
    _keys(formula, ("base", step), label)
    _integer(formula["base"], label + ".base", minimum=minimum)
    _integer(formula[step], label + "." + step)


def _validate_level_growth(value, label, *, per_level_key, cap_key):
    _keys(value, ("base", per_level_key, cap_key), label)
    _integer(value["base"], label + ".base", minimum=1)
    _integer(value[per_level_key], label + "." + per_level_key)
    _integer(value[cap_key], label + "." + cap_key, minimum=value["base"])


def _linear_formula_value(formula, step, index, label):
    result = formula["base"] + formula[step] * index
    if result > MAX_CLIENT_INT:
        raise OverflowError(label + " exceeds client range")
    return result


def _validate_character_progression(data):
    _keys(data, ("initial_level", "initial_total_experience",
                 "initial_reinforcement_rank", "initial_breakthrough_tier",
                 "experience_formula",
                 "attribute_growth_basis_points_per_level", "reinforcement",
                 "breakthrough"),
          "character progression")
    _validate_experience_formula(data["experience_formula"], "character experience formula")
    _integer(data["attribute_growth_basis_points_per_level"],
             "character attribute growth rate", maximum=10000)

    reinforcement = data["reinforcement"]
    _keys(reinforcement, ("max_rank", "required_level_formula", "material_cost_formula",
                          "money_cost_formula", "attribute_bonus_basis_points_per_rank"),
          "character reinforcement")
    _integer(reinforcement["max_rank"], "character reinforcement max rank", minimum=1)
    for name, step, minimum in (
            ("required_level_formula", "per_rank", 1),
            ("material_cost_formula", "per_rank", 1),
            ("money_cost_formula", "per_rank", 0)):
        _validate_linear_formula(reinforcement[name], "reinforcement " + name,
                                 step, minimum=minimum)
        _linear_formula_value(reinforcement[name], step,
                              reinforcement["max_rank"] - 1, "reinforcement " + name)
    _integer(reinforcement["attribute_bonus_basis_points_per_rank"],
             "reinforcement attribute bonus", maximum=10000)

    breakthrough = data["breakthrough"]
    _keys(breakthrough, ("max_tier", "required_level_formula", "material_cost_formula",
                         "money_cost_formula", "level_cap_increase_per_tier",
                         "attribute_bonus_basis_points_per_tier"),
          "character breakthrough")
    _integer(breakthrough["max_tier"], "character breakthrough max tier",
             minimum=1, maximum=1000)
    _integer(breakthrough["level_cap_increase_per_tier"],
             "character level increase per breakthrough")
    for name, step, minimum in (
            ("required_level_formula", "per_tier", 1),
            ("material_cost_formula", "per_tier", 1),
            ("money_cost_formula", "per_tier", 0)):
        _validate_linear_formula(breakthrough[name], "breakthrough " + name,
                                 step, minimum=minimum)
        _linear_formula_value(breakthrough[name], step,
                              breakthrough["max_tier"] - 1, "breakthrough " + name)
    _integer(breakthrough["attribute_bonus_basis_points_per_tier"],
             "character breakthrough attribute bonus", maximum=10000)

    _integer(data["initial_level"], "initial character level", minimum=1)
    _integer(data["initial_total_experience"], "initial character experience")
    _integer(data["initial_reinforcement_rank"], "initial character reinforcement rank")
    _integer(data["initial_breakthrough_tier"], "initial character breakthrough tier")
    if (data["initial_reinforcement_rank"] > reinforcement["max_rank"]
            or data["initial_breakthrough_tier"] > breakthrough["max_tier"]):
        raise ValueError("initial character progression exceeds configured limits")
    if (commander_level_for_total_experience(
                data["initial_total_experience"], data["experience_formula"])
            != data["initial_level"]):
        raise ValueError("initial character experience does not match level")


def load_character_progression(path=None):
    return _load(path or CONFIG_DIR / "character_progression.json",
                 _validate_character_progression)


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


def character_experience_required(level, progression, em_maxlv, breakthrough_tier=0):
    max_level = character_max_level(progression, em_maxlv, breakthrough_tier)
    if type(level) is not int or not 1 <= level < max_level:
        raise ValueError("character is at or outside its em_maxlv")
    return commander_experience_required(level, progression["experience_formula"])


def character_cumulative_experience_for_level(level, progression, em_maxlv,
                                              breakthrough_tier=0):
    max_level = character_max_level(progression, em_maxlv, breakthrough_tier)
    if type(level) is not int or not 1 <= level <= max_level:
        raise ValueError("character level is outside its level cap")
    return commander_cumulative_experience_for_level(
        level, progression["experience_formula"])


def character_level_for_total_experience(total_experience, progression,
                                         em_maxlv, breakthrough_tier=0):
    if type(total_experience) is not int or not 0 <= total_experience <= MAX_CLIENT_INT:
        raise ValueError("invalid character total experience")
    max_level = character_max_level(progression, em_maxlv, breakthrough_tier)
    low, high = 1, max_level + 1
    formula = progression["experience_formula"]
    while low + 1 < high:
        middle = (low + high) // 2
        if _cumulative_experience(middle, formula) <= total_experience:
            low = middle
        else:
            high = middle
    return low


def character_reinforcement_cost(target_rank, progression):
    _validate_character_progression(progression)
    reinforcement = progression["reinforcement"]
    if type(target_rank) is not int or not 1 <= target_rank <= reinforcement["max_rank"]:
        raise ValueError("invalid character reinforcement rank")
    offset = target_rank - 1
    return {
        "required_level": _linear_formula_value(
            reinforcement["required_level_formula"], "per_rank", offset,
            "reinforcement required level"),
        "material_count": _linear_formula_value(
            reinforcement["material_cost_formula"], "per_rank", offset,
            "reinforcement material cost"),
        "money_cost": _linear_formula_value(
            reinforcement["money_cost_formula"], "per_rank", offset,
            "reinforcement money cost"),
    }


def character_breakthrough_cost(target_tier, progression, em_maxlv):
    _validate_character_progression(progression)
    breakthrough = progression["breakthrough"]
    if type(target_tier) is not int or not 1 <= target_tier <= breakthrough["max_tier"]:
        raise ValueError("invalid character breakthrough tier")
    offset = target_tier - 1
    return {
        "required_level": _linear_formula_value(
            breakthrough["required_level_formula"], "per_tier", offset,
            "breakthrough required level"),
        "material_count": _linear_formula_value(
            breakthrough["material_cost_formula"], "per_tier", offset,
            "breakthrough material cost"),
        "money_cost": _linear_formula_value(
            breakthrough["money_cost_formula"], "per_tier", offset,
            "breakthrough money cost"),
        "new_max_level": character_max_level(progression, em_maxlv, target_tier),
    }


def character_attributes(level, progression, em_maxlv, base_attributes, *,
                         breakthrough_tier=0,
                         reinforcement_rank=0):
    max_level = character_max_level(progression, em_maxlv, breakthrough_tier)
    reinforcement = progression["reinforcement"]
    if type(level) is not int or not 1 <= level <= max_level:
        raise ValueError("character level is outside its level cap")
    if (type(reinforcement_rank) is not int
            or not 0 <= reinforcement_rank <= reinforcement["max_rank"]):
        raise ValueError("invalid character reinforcement rank")
    if not isinstance(base_attributes, Mapping):
        raise ValueError("invalid character base attributes")
    _keys(base_attributes, ("hp", "attack", "recovery"), "character base attributes")
    result = {}
    for name, base_value in base_attributes.items():
        _integer(base_value, "character base attribute " + name, minimum=1)
        value = base_value * (
            10000 + progression["attribute_growth_basis_points_per_level"] * (level - 1)
        ) // 10000
        value = value * (
            10000 + reinforcement["attribute_bonus_basis_points_per_rank"] * reinforcement_rank
        ) // 10000
        value = value * (
            10000 + progression["breakthrough"][
                "attribute_bonus_basis_points_per_tier"] * breakthrough_tier
        ) // 10000
        if value > MAX_CLIENT_INT:
            raise OverflowError("character attribute exceeds client range")
        result[name] = value
    return result


def _validate_recovery(data):
    _keys(data, ("initial_stamina", "initial_bp", "stamina_cap_formula",
                 "stamina_seconds_per_point", "bp_cap", "bp_seconds_per_point",
                 "stamina_costs", "bp_costs"), "recovery rules")
    _integer(data["initial_stamina"], "initial stamina")
    _integer(data["initial_bp"], "initial BP")
    stamina = data["stamina_cap_formula"]
    _keys(stamina, ("base", "per_commander_level"), "stamina cap formula")
    _integer(stamina["base"], "stamina cap base", minimum=1)
    _integer(stamina["per_commander_level"], "stamina cap per commander level")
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


def load_recovery_rules(path=None):
    return _load(path or CONFIG_DIR / "recovery.json", _validate_recovery)


def stamina_cap_for_commander_level(commander_level, recovery_rules):
    if type(commander_level) is not int or commander_level < 1:
        raise ValueError("invalid commander level for stamina cap")
    formula = recovery_rules["stamina_cap_formula"]
    cap = formula["base"] + formula["per_commander_level"] * (commander_level - 1)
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


def load_economy_rewards(path=None):
    return _load(path or CONFIG_DIR / "economy_rewards.json", _validate_economy_rewards)


def _validate_boss_combat(data):
    _keys(data, ("default_max_hp", "tutorial_max_hp", "encounter_overrides",
                 "reward_overrides", "escape_seconds", "scoring", "rewards"),
          "boss combat")
    for name in ("default_max_hp", "tutorial_max_hp", "escape_seconds"):
        _integer(data[name], "boss " + name, minimum=1)
    overrides = data["encounter_overrides"]
    if not isinstance(overrides, Mapping):
        raise ValueError("invalid boss encounter overrides")
    for encounter, hp in overrides.items():
        if not isinstance(encounter, str) or not encounter:
            raise ValueError("invalid boss encounter key")
        _integer(hp, "boss encounter HP", minimum=1)
    reward_overrides = data["reward_overrides"]
    if not isinstance(reward_overrides, Mapping):
        raise ValueError("invalid boss reward overrides")
    for encounter, rewards in reward_overrides.items():
        if not isinstance(encounter, str) or not encounter:
            raise ValueError("invalid boss reward key")
        _validate_rewards(rewards, "boss encounter rewards",
                          ("participation", "win_first_clear", "win_repeat", "loss"))
    scoring = data["scoring"]
    _keys(scoring, ("points_per_damage", "damage_point_cap", "boost_rate_min",
                    "boost_rate_max", "reward_multiplier_cap"), "boss scoring")
    _integer(scoring["points_per_damage"], "boss points per damage", minimum=1)
    _integer(scoring["damage_point_cap"], "boss damage point cap", minimum=1)
    _number(scoring["boost_rate_min"], "boss boost rate minimum")
    _number(scoring["boost_rate_max"], "boss boost rate maximum")
    _number(scoring["reward_multiplier_cap"], "boss reward multiplier cap")
    if (scoring["boost_rate_max"] < scoring["boost_rate_min"]
            or scoring["reward_multiplier_cap"] < scoring["boost_rate_max"]):
        raise ValueError("invalid boss scoring range")
    _validate_rewards(data["rewards"], "boss rewards",
                      ("participation", "win_first_clear", "win_repeat", "loss"))


def load_boss_combat(path=None):
    return _load(path or CONFIG_DIR / "boss_combat.json", _validate_boss_combat)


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


def load_home_menu(path=None):
    return _load(path or CONFIG_DIR / "home_menu.json", _validate_home_menu)
