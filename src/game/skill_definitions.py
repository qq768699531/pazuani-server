"""Independent skill/effect data validation; local IDs are not original-game IDs."""

import copy
import math

from game.domain.numeric_rules import MIN_CLIENT_INT, index_definitions, is_client_int


ATTRIBUTES = ("炎", "氷", "嵐", "聖", "魔")
COLOR_FIELDS = tuple("em_cnat_" + color for color in ("red", "blue", "green", "yellow", "purple"))
SKILLS = ("em_cnat", "em_cnat2", "em_cnat3", "em_cnat4")
SPECIAL_STRINGS = frozenset(("em_spatname", "em_spatinst"))
SPECIAL_FIELDS = ("em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid")
SPECIAL_INTS = frozenset(SPECIAL_FIELDS)
SKILL_STRINGS = frozenset(("em_cnatname", "em_cnatinst"))
SKILL_INTS = frozenset(("em_cnattypeid", "em_cnat_pink", "em_cnat_countup", "em_cnat_ci"))
SKILL_NUMBERS = frozenset((
    "em_cnat_red", "em_cnat_blue", "em_cnat_green", "em_cnat_yellow",
    "em_cnat_purple", "em_cnat_leaderat", "em_cnat_friendat", "em_cnat_leaderdf",
    "em_cnat_dropdaruma", "em_cnat_dropitem", "em_cnat_dropbox", "em_cnat_bossget",
    "em_cnat_cf",
))


def valid_special_override(values, indexes):
    return (isinstance(values, dict) and bool(values) and values.keys() <= SPECIAL_INTS
            and all(is_client_int(value, MIN_CLIENT_INT) for value in values.values())
            and ("em_geo" not in values or values["em_geo"] - 1 in indexes["special"]))


def validate_skill(value, kind, *, effect=False):
    if kind == "special":
        strings, integers, numbers = SPECIAL_STRINGS, SPECIAL_INTS, ()
    elif kind == "skill":
        strings, integers, numbers = SKILL_STRINGS, SKILL_INTS, SKILL_NUMBERS
    else:
        raise ValueError("unknown skill kind")
    if effect:
        strings = frozenset()
    if not isinstance(value, dict) or set(value) != strings | integers | set(numbers):
        raise ValueError("invalid character parameters")
    if any(not isinstance(value[key], str) for key in strings):
        raise ValueError("invalid character parameters")
    if any(not is_client_int(value[key], MIN_CLIENT_INT) for key in integers):
        raise ValueError("invalid character parameters")
    for key in numbers:
        number = value[key]
        if type(number) not in (int, float):
            raise ValueError("invalid character parameters")
        try:
            if not math.isfinite(number):
                raise ValueError("invalid character parameters")
        except OverflowError:
            raise ValueError("invalid character parameters") from None


def type_indexes(rows):
    if not isinstance(rows, dict) or set(rows) != {"skill", "special"}:
        raise ValueError("invalid skill type indexes")
    result = {}
    for kind, values in rows.items():
        if (not isinstance(values, list) or not values
                or any(not is_client_int(value) for value in values)
                or len(set(values)) != len(values)):
            raise ValueError(f"invalid {kind} type indexes")
        result[kind] = frozenset(values)
    return result


def typed_parameter(reference, kind, indexes):
    if (not isinstance(reference, dict) or set(reference) != {"type_index", "param"}
            or not isinstance(reference["param"], dict)):
        raise ValueError("invalid indexed skill reference")
    index = reference["type_index"]
    if index is not None and (not is_client_int(index) or index not in indexes[kind]):
        raise ValueError(f"unknown {kind} type index: {index!r}")
    field = "em_geo" if kind == "special" else "em_cnattypeid"
    if field in reference["param"]:
        raise ValueError(f"indexed skill parameter must not contain {field}")
    param = {**reference["param"], field: 0 if index is None else index + 1}
    validate_skill(param, kind)
    return param


def parse(skills, effects, indexes):
    """Validate the entire library, including entries no character references yet."""
    skills, effects = index_definitions(skills, "id", "skill"), index_definitions(effects, "id", "skill effect")
    type_indexes(indexes)
    for effect in effects.values():
        if (set(effect) != {"id", "kind", "param"} or effect["kind"] not in ("special", "skill")
                or not isinstance(effect["param"], dict)):
            raise ValueError(f"invalid skill effect definition: effect_id={effect['id']}")
        validate_skill(effect["param"], effect["kind"], effect=True)
    result = {}
    for skill in skills.values():
        if (set(skill) != {"id", "kind", "name", "description", "effect_id"}
                or skill["kind"] not in ("special", "skill")
                or any(not isinstance(skill[key], str) for key in ("name", "description"))):
            raise ValueError(f"invalid skill definition: skill_id={skill['id']}")
        effect_id = skill["effect_id"]
        if not is_client_int(effect_id) or effect_id not in effects:
            raise ValueError(f"skill effect association unavailable: skill_id={skill['id']} "
                             f"effect_id={effect_id!r}")
        effect = effects[effect_id]
        if effect["kind"] != skill["kind"]:
            raise ValueError(f"skill effect kind mismatch: skill_id={skill['id']} effect_id={effect_id}")
        if effect_id != skill["id"]:
            raise ValueError("skill or special must own its effect")
        param = copy.deepcopy(effect["param"])
        if skill["kind"] == "special":
            param.update({"em_spatname": skill["name"], "em_spatinst": skill["description"]})
        else:
            param.update({"em_cnatname": skill["name"], "em_cnatinst": skill["description"]})
        result[skill["id"]] = {"kind": skill["kind"], "param": param}
    return result
