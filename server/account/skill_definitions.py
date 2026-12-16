"""Independent skill/effect data validation; local IDs are not original-game IDs."""

import copy
import logging

import character_detail
from database import definitions as definition_database
def _identifier(value):
    return type(value) is int and 0 <= value < 2 ** 31


def _index(rows, kind):
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{kind} definitions must be a nonempty list")
    result = {}
    for row in rows:
        if (not isinstance(row, dict) or not _identifier(row.get("id"))
                or row["id"] in result):
            raise ValueError(f"invalid {kind} definition")
        result[row["id"]] = row
    return result


def type_indexes(rows=None):
    if rows is None:
        rows = definition_database.read_indexes()
    if not isinstance(rows, dict) or set(rows) != {"skill", "special"}:
        raise ValueError("invalid skill type indexes")
    result = {}
    for kind, values in rows.items():
        if (not isinstance(values, list) or not values
                or any(not _identifier(value) for value in values)
                or len(set(values)) != len(values)):
            raise ValueError(f"invalid {kind} type indexes")
        result[kind] = frozenset(values)
    return result


def typed_parameter(reference, kind, indexes):
    if (not isinstance(reference, dict) or set(reference) != {"type_index", "param"}
            or not isinstance(reference["param"], dict)):
        raise ValueError("invalid indexed skill reference")
    index = reference["type_index"]
    if index is not None and (not _identifier(index) or index not in indexes[kind]):
        raise ValueError(f"unknown {kind} type index: {index!r}")
    field = "em_geo" if kind == "special" else "em_cnattypeid"
    if field in reference["param"]:
        raise ValueError(f"indexed skill parameter must not contain {field}")
    param = {**reference["param"], field: 0 if index is None else index + 1}
    if kind == "special":
        character_detail._parameters(param, character_detail.SPECIAL_STRINGS,
                                     character_detail.SPECIAL_INTS)
    else:
        character_detail._parameters(param, character_detail.SKILL_STRINGS,
                                     character_detail.SKILL_INTS, character_detail.SKILL_NUMBERS)
    return param


def parse(skills, effects, indexes=None):
    """Validate the entire library, including entries no character references yet."""
    skills, effects = _index(skills, "skill"), _index(effects, "skill effect")
    known_types = type_indexes(indexes)
    unknown_types = []
    for effect in effects.values():
        if (set(effect) != {"id", "kind", "param"} or effect["kind"] not in ("special", "skill")
                or not isinstance(effect["param"], dict)):
            raise ValueError(f"invalid skill effect definition: effect_id={effect['id']}")
        integers = (character_detail.SPECIAL_INTS if effect["kind"] == "special"
                    else character_detail.SKILL_INTS)
        numbers = frozenset() if effect["kind"] == "special" else character_detail.SKILL_NUMBERS
        character_detail._parameters(effect["param"], frozenset(), integers, numbers)
        if effect["kind"] == "skill":
            raw = effect["param"]["em_cnattypeid"]
            index = -1 if raw == 10000 else raw - 1
            unknown = index != -1 and index not in known_types["skill"]
        else:
            raw = effect["param"]["em_geo"]
            index = raw - 1
            unknown = raw > 0 and index not in known_types["special"]
        if unknown:
            unknown_types.append((effect["id"], effect["kind"], raw))
    if unknown_types:
        logging.warning("Skill effects contain indexes not present in the recovered client types: "
                        "count=%d sample=%s", len(unknown_types), unknown_types[:10])
    result = {}
    for skill in skills.values():
        if (set(skill) != {"id", "kind", "name", "description", "effect_id"}
                or skill["kind"] not in ("special", "skill")
                or any(not isinstance(skill[key], str) for key in ("name", "description"))):
            raise ValueError(f"invalid skill definition: skill_id={skill['id']}")
        effect_id = skill["effect_id"]
        if not _identifier(effect_id) or effect_id not in effects:
            raise ValueError(f"skill effect association unavailable: skill_id={skill['id']} "
                             f"effect_id={effect_id!r}")
        effect = effects[effect_id]
        if effect["kind"] != skill["kind"]:
            raise ValueError(f"skill effect kind mismatch: skill_id={skill['id']} effect_id={effect_id}")
        param = copy.deepcopy(effect["param"])
        if skill["kind"] == "special":
            param.update({"em_spatname": skill["name"], "em_spatinst": skill["description"]})
        else:
            param.update({"em_cnatname": skill["name"], "em_cnatinst": skill["description"]})
        if skill["kind"] == "special":
            character_detail._parameters(param, character_detail.SPECIAL_STRINGS,
                                         character_detail.SPECIAL_INTS)
        else:
            character_detail._parameters(param, character_detail.SKILL_STRINGS,
                                         character_detail.SKILL_INTS, character_detail.SKILL_NUMBERS)
        result[skill["id"]] = {"kind": skill["kind"], "param": param}
    return result


def load(directory):
    skills, effects, indexes = definition_database.read_skill_library(directory)
    return parse(skills, effects, indexes)
