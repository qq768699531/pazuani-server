"""Independent skill/effect data validation; local IDs are not original-game IDs."""

import copy
import json
import logging
from pathlib import Path

import character_detail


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


def _type_indexes(kind):
    path = Path(__file__).with_name(f"{kind}_type_indexes.json")
    values = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(values, list) or not values
            or any(not _identifier(value) for value in values)
            or len(set(values)) != len(values)):
        raise ValueError(f"invalid {kind} type indexes")
    return frozenset(values)


def parse(skills, effects):
    """Validate the entire library, including entries no character references yet."""
    skills, effects = _index(skills, "skill"), _index(effects, "skill effect")
    type_indexes = {kind: _type_indexes(kind) for kind in ("skill", "special")}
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
            unknown = index != -1 and index not in type_indexes["skill"]
        else:
            raw = effect["param"]["em_geo"]
            index = raw - 1
            unknown = raw > 0 and index not in type_indexes["special"]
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
    directory = Path(directory)
    return parse(*(json.loads(directory.joinpath(name).read_text(encoding="utf-8"))
                   for name in ("skills.json", "skill_effects.json")))
