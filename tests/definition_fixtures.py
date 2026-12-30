"""隔离测试库的定义读写。"""

from collections.abc import Mapping

from database import core, tables as t
from database.definitions import _indexes, read_connection, read_skill_library
from game import skill_definitions, story_gifts, tutorial_catalog
from game.domain.numeric_rules import _keys, _integer, _number, _validate_rewards
from game.numeric_rules import _load
from tools.definition_import import write_rules


SKILL_IDENTIFIERS = frozenset(("em_cnattypeid", "em_cnat_ci"))


def read(path):
    with core.connect(path) as db:
        return read_connection(db)


def save_story_character(path, row):
    if (not isinstance(row, dict) or set(row) != {"id", "name", "model_id", "star_id"}
            or type(row["id"]) is not int or row["id"] != 32000
            or not isinstance(row["name"], str) or not row["name"].strip()
            or type(row["model_id"]) is not int
            or type(row["star_id"]) is not int or not 0 <= row["star_id"] < 2 ** 31):
        raise ValueError("invalid story character definition")
    with core.connect(path) as db:
        db.begin(write=True)
        with db:
            if db.get(t.CharacterModels, model_id=row["model_id"]) is None:
                raise ValueError("invalid story character definition")
            db.sync(t.StoryCharacters(**row))


def save_tutorials(path, rows, characters):
    tutorial_catalog.parse(rows, characters)
    with core.connect(path) as db, db:
        db.begin(write=True)
        selections, stories = [], []
        for row in rows:
            selections.append(t.TutorialSelections(row["selection"], row["character_id"]))
            for story in row["stories"]:
                response = story["response"]
                stories.append(t.TutorialStories(
                    row["selection"], story["adv_part_id"], story["area_id"],
                    response["top_event_id"], response["start_event_id"],
                    response["end_event_id"], response["home_event_id"]))
        db.replace_all(t.TutorialStories, stories)
        db.replace_all(t.TutorialSelections, selections)


def save_story_gifts(path, rows):
    story_gifts.parse_catalog(rows)
    with core._write_transaction(path) as db:
        db.replace_all(t.StoryGiftDefinitions, (t.StoryGiftDefinitions(**row) for row in rows))


def save_rules(path, domain, value):
    with core.connect(path) as db:
        db.begin(write=True)
        with db:
            write_rules(db, domain, value)


def read_indexes(path):
    with core.connect(path) as db:
        return _indexes(db)


def assign_specials(path, assignments):
    with core.connect(path) as db, db:
        for character_id, special_id in assignments:
            if (type(character_id) is not int or type(special_id) is not int
                    or db.get(t.Specials, id=special_id) is None):
                raise ValueError("invalid special assignment")
            if db.change(t.CharacterSkills, dict(special_id=special_id), id=character_id).rowcount != 1:
                raise ValueError(f"unknown character_id={character_id}")


def assign_local_special_types(path):
    """Replace only the old type-100 assignment; never modify explicit type overrides."""
    from game import puzzle_rules
    from game import character_definitions

    with core.connect(path) as db, db:
        db.begin(write=True)
        records, indexes = read_connection(db)
        catalog = character_definitions.parse(*records, indexes=indexes)
        parameters = {row["id"]: row for row in records[1]}
        skills = {row["id"]: row for row in records[2]}
        effects = {row["id"]: row for row in records[3]}
        next_id = max((*skills, *effects)) + 1
        generated, assignments = {}, []
        for identifier in sorted(catalog):
            parameter = parameters[identifier]
            if ("em_geo" in parameter.get("special_override", {})
                    or catalog[identifier]["param"]["em_spat"]["em_geo"] != 100):
                continue
            source_id = parameter["skill_ids"]["em_spat"]
            geo = identifier % 20 + 1
            key = (source_id, geo)
            if key not in generated:
                source = skills[source_id]
                source_effect = effects[source["effect_id"]]
                name, description = puzzle_rules.special_text(geo)
                skill = {**source, "id": next_id, "effect_id": next_id,
                         "name": name, "description": description}
                effect = {"id": next_id, "kind": "special",
                          "param": {**source_effect["param"], "em_geo": geo}}
                records[2].append(skill)
                records[3].append(effect)
                generated[key] = next_id
                next_id += 1
            parameter["skill_ids"]["em_spat"] = generated[key]
            assignments.append((parameter["skill_ids"]["em_spat"], identifier))
        character_definitions.parse(*records, indexes=indexes)
        added = set(generated.values())
        db.add_all(t.Specials(row["id"], row["name"], row["description"], row["effect_id"])
                   for row in records[2] if row["id"] in added)
        db.add_all(t.SpecialEffects(id=row["id"], **row["param"]) for row in records[3] if row["id"] in added)
        db.change_many(t.CharacterSkills, (t.CharacterSkills.special_id,), assignments)
        return len(assignments)


def _protection_skills(records):
    available = {}
    for record in records[2]:
        if record["kind"] == "skill":
            effect = next(item for item in records[3] if item["id"] == record["effect_id"])
            if effect["param"]["em_cnattypeid"] in (56, 57):
                available[effect["param"]["em_cnattypeid"]] = record["id"]
    if set(available) != {56, 57}:
        raise ValueError("the two local protection skill records are required")
    return available


def _fill_empty_skills(parameter, catalog, available):
    changed = False
    for position, field in enumerate(("em_cnat", "em_cnat2", "em_cnat3", "em_cnat4")):
        old = catalog[parameter["id"]]["param"][field]
        if old["em_cnattypeid"] == 0 and old["em_cnatname"] == "Default skill":
            parameter["skill_ids"][field] = available[56 + (parameter["id"] + position) % 2]
            changed = True
    return changed


def assign_local_ordinary_skills(path):
    """Fill the legacy empty slots with the two verified parameter-independent types."""
    from game import character_definitions

    with core.connect(path) as db, db:
        db.begin(write=True)
        records, indexes = read_connection(db)
        catalog = character_definitions.parse(*records, indexes=indexes)
        available = _protection_skills(records)
        changes = []
        for parameter in records[1]:
            changed = _fill_empty_skills(parameter, catalog, available)
            if changed:
                changes.append((*(parameter["skill_ids"][key] for key in
                                  ("em_cnat", "em_cnat2", "em_cnat3", "em_cnat4")), parameter["id"]))
        character_definitions.parse(*records, indexes=indexes)
        skills = t.CharacterSkills
        db.change_many(skills, (skills.skill_1, skills.skill_2, skills.skill_3, skills.skill_4), changes)
        return len(changes)


def load_skills(directory):
    skills, effects, indexes = read_skill_library(directory)
    return skill_definitions.parse(skills, effects, indexes)


def load_boss_combat(path):
    return _load("boss_combat_rules", path, _validate_boss_combat)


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
