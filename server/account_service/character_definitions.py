"""Typed character definitions; numeric attributes are provisional, not original values."""

import copy
import json
import math
from pathlib import Path

import character_detail


PARAM_IDENTIFIERS = frozenset((
    "em_id", "rarity_id", "named", "model_id", "em_attribute", "em_race", "em_crest",
    "em_darumadroprateid", "em_itemdroprateid", "em_shadow", "atk_effect", "book_no", "em_maxlv",
    "awake_skill_1", "awake_skill_2", "awake_skill_3", "awake_skill_change",
    "costume_change_id", "grace_slot_get_list_id",
))
PARAM_INTS = frozenset((
    "cost", "em_cnt", "em_atmini", "em_atmax", "em_remini", "em_remax",
    "em_money", "em_exp", "em_def", "atk_num", "anitama", "anitama_awake", "em_grace_max",
))
PARAM_LONGS = frozenset(("em_hpmini", "em_hpmax", "em_hpnow"))
PARAM_DOUBLES = frozenset(("em_hprate", "em_atrate", "em_rerate", "em_defrate"))
PARAM_STRINGS = frozenset(("em_name", "em_race_name"))
SKILLS = ("em_cnat", "em_cnat2", "em_cnat3", "em_cnat4")
SKILL_IDENTIFIERS = frozenset(("em_cnattypeid", "em_cnat_ci"))


def values():
    data = json.loads(Path(__file__).with_name("character_values.json").read_text(encoding="utf-8"))
    keys = {"character_attribute", "skill_attribute", "awake_attribute",
            "initial_level", "initial_experience"}
    if (not isinstance(data, dict) or set(data) != keys
            or any(not _integer(data[key]) for key in keys) or data["initial_level"] == 0):
        raise ValueError("invalid provisional character values")
    return data


def _integer(value):
    return type(value) is int and 0 <= value < 2 ** 31


def _signed_integer(value):
    return type(value) is int and -(2 ** 31) <= value < 2 ** 31


def _parameters(source):
    """Require identity and text explicitly; fill only numeric attributes."""
    required = PARAM_IDENTIFIERS | PARAM_STRINGS | {"has_description", "em_spat", *SKILLS}
    optional = PARAM_INTS | PARAM_LONGS | PARAM_DOUBLES
    if (not isinstance(source, dict) or not required <= source.keys()
            or source.keys() - required - optional
            or any(not _signed_integer(source[key]) for key in PARAM_IDENTIFIERS)
            or source["em_maxlv"] < 1
            or any(not isinstance(source[key], str) for key in PARAM_STRINGS)
            or not source["em_name"].strip() or type(source["has_description"]) is not bool):
        raise ValueError("incomplete character identity")
    param = copy.deepcopy(source)
    defaults = values()
    for key in PARAM_INTS | PARAM_LONGS:
        param.setdefault(key, defaults["character_attribute"])
        limit = 2 ** 63 if key in PARAM_LONGS else 2 ** 31
        if type(param[key]) is not int or not -limit <= param[key] < limit:
            raise ValueError("invalid provisional character attribute")
    for key in PARAM_DOUBLES:
        param.setdefault(key, float(defaults["character_attribute"]))
        if (type(param[key]) not in (int, float) or not -1e308 <= param[key] <= 1e308
                or not math.isfinite(param[key])):
            raise ValueError("invalid provisional character attribute")
        param[key] = float(param[key])
    character_detail._parameters(
        param["em_spat"], character_detail.SPECIAL_STRINGS, character_detail.SPECIAL_INTS)
    for key in SKILLS:
        skill = param[key]
        required_skill = character_detail.SKILL_STRINGS | SKILL_IDENTIFIERS
        attributes = (character_detail.SKILL_INTS - SKILL_IDENTIFIERS
                      | character_detail.SKILL_NUMBERS)
        if (not isinstance(skill, dict) or not required_skill <= skill.keys()
                or skill.keys() - required_skill - attributes):
            raise ValueError("incomplete character skill")
        for field in attributes:
            skill.setdefault(field, defaults["skill_attribute"] if field in character_detail.SKILL_INTS
                             else float(defaults["skill_attribute"]))
        character_detail._parameters(
            skill, character_detail.SKILL_STRINGS, character_detail.SKILL_INTS,
            character_detail.SKILL_NUMBERS)
    return param


def parse(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("character definitions must be a nonempty list")
    catalog, numbers = {}, set()
    for row in rows:
        if (not isinstance(row, dict)
                or set(row) != {"id", "name", "model_id", "rarity", "collection_no", "param",
                                "awake_model_id"}
                or any(not _integer(row[key]) for key in (
                    "id", "model_id", "rarity", "collection_no", "awake_model_id"))
                or not isinstance(row["name"], str) or not row["name"].strip()
                or row["id"] in catalog or row["collection_no"] in numbers):
            raise ValueError("invalid character definition")
        param = _parameters(row["param"])
        if (param["em_id"] != row["id"] or param["model_id"] != row["model_id"]
                or param["rarity_id"] != row["rarity"] or param["em_name"] != row["name"]):
            raise ValueError("conflicting character definition")
        catalog[row["id"]] = {**copy.deepcopy(row), "param": param,
                              "numeric_status": "provisional"}
        numbers.add(row["collection_no"])
    return catalog


def load(path):
    return None if not path else parse(json.loads(Path(path).read_text(encoding="utf-8")))


def stock_character(catalog, character_id, serial_no=0):
    if catalog is None or character_id not in catalog or "param" not in catalog[character_id]:
        raise LookupError("complete character definition unavailable")
    if not _integer(serial_no):
        raise ValueError("invalid character serial number")
    param = copy.deepcopy(catalog[character_id]["param"])
    defaults = values()
    return {
        "auto_sell_awake_ret": False, "char_id": character_id, "serial_no": serial_no,
        "lv": defaults["initial_level"], "exp": defaults["initial_experience"], "param": param,
        "awake_param": {
            **{key: defaults["awake_attribute"] for key in (
                "hp_up", "atk_up", "rec_up", "sp_up", "cost", "sell")},
            "lv": defaults["initial_level"], "lv_max": False,
            "awake_model_id": catalog[character_id]["awake_model_id"],
        },
        "entry_date": 0, "new_flag": True, "favorites": 0, "awake": 0,
        "grace": [], "skill": [], "grace_num": 0,
        "costume_change_id": param["costume_change_id"], "is_first": True,
        "isGraceSynthesis": False, "uid": serial_no,
    }
