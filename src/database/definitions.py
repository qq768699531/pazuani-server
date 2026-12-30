"""Semantic access to character, skill and star definitions."""

import json
import math

from sqlalchemy import select

from . import core
from . import definition_fields as fields
from . import tables as t


# 待核实映射。v8 的一星 ID 为 0，二星和三星仅在读取时补齐。
STAR_LEVELS = {0: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7}


_RULE_TABLES = {model.__tablename__: model for model in (
    t.CommanderProgressionRules, t.CharacterProgressionRules, t.CharacterSynthesisRules,
    t.CharacterInitialValues, t.RecoveryRules, t.EconomyRules, t.BossCombatRules, t.HomeMenuRules,
)}
_LIBRARIES = {"skill": (t.Skills, t.SkillEffects, t.SkillTypes),
              "special": (t.Specials, t.SpecialEffects, t.SpecialTypes)}


def _indexes(db):
    return {kind: [row.type_index for row in db.find(types, order_by=(types.type_index,))]
            for kind, (_, _, types) in _LIBRARIES.items()}


def _read_libraries(db):
    skills, effects = [], []
    for kind, (skill, effect, _) in _LIBRARIES.items():
        skills.extend(dict(row.record(), kind=kind) for row in db.find(skill, order_by=(skill.id,)))
        for row in db.find(effect, order_by=(effect.id,)):
            param = row.record()
            effects.append({"id": param.pop("id"), "kind": kind, "param": param})
    return skills, effects, _indexes(db)


def insert_skill_with_effect(db, row, effect):
    kind = row.get("kind", "skill")
    skill, params, _ = _LIBRARIES[kind]
    db.add(params(id=effect["id"], **effect["param"]))
    db.add(skill(row["id"], row["name"], row["description"], row["effect_id"]))


def read_client_symbols(path):
    with core.connect(path) as db:
        return db.fetch(t.ClientSymbols, order_by=(t.ClientSymbols.enum_name, t.ClientSymbols.value)).fetchall()


def read_skill_library(path):
    with core.connect(path) as db:
        return _read_libraries(db)


def awakening_rules(db):
    rules = {}
    for kind, key, slot, name, level in db.fetch(t.AwakeningRules):
        rules.setdefault((kind, key), {})[slot] = (name, level)
    return rules


def read_connection(db, *, character_id=None):
    """Read one admin detail or the full catalog with libraries in the same snapshot."""
    c, m, p, k = t.Characters, t.CharacterModels, t.CharacterParameters, t.CharacterSkills
    identity = select(c, m.model_id, m.awake_model_id, m.costume_model_id).outerjoin(m, c.id == m.id)
    stats = (select(p, c.id.label("em_id"), c.name.label("em_name"), m.model_id,
                    c.star_id.label("rarity_id"), c.collection_no.label("book_no"), m.awake_model_id,
                    k.special_id, k.skill_1, k.skill_2, k.skill_3, k.skill_4)
             .select_from(p).outerjoin(c, c.id == p.id).outerjoin(m, m.id == p.id).outerjoin(k, k.id == p.id))
    filters = {}
    if character_id is not None:
        identity = identity.where(c.id == character_id)
        stats = stats.where(p.id == character_id)
        filters["id"] = character_id
    characters, collections = [], []
    for row in db.mappings(identity.order_by(c.id)):
        collections.append({"id": row["id"], "collection_no": row.pop("collection_no")})
        characters.append(row)
    if character_id is not None and not characters:
        raise LookupError("character not found")
    parameters = []
    for row in db.mappings(stats.order_by(p.id)):
        param = {key: row[key] for key in fields.CHARACTER}
        # StockChara stores the selected outfit per card. Only the wire format uses -1.
        param["costume_change_id"] = 0
        if type(param["has_description"]) is not int or param["has_description"] not in (0, 1):
            raise ValueError("invalid character description flag")
        param["has_description"] = bool(param["has_description"])
        awake = {key: row["awake_" + key] for key in fields.AWAKE_VALUES}
        awake["awake_model_id"] = row["awake_model_id"]
        if type(awake["lv_max"]) is not int or awake["lv_max"] not in (0, 1):
            raise ValueError("invalid awake maximum flag")
        awake["lv_max"] = bool(awake["lv_max"])
        parameters.append({"id": row["id"], "param": param, "awake_param": awake,
                           "skill_ids": dict(em_spat=row["special_id"], em_cnat=row["skill_1"],
                                             em_cnat2=row["skill_2"], em_cnat3=row["skill_3"],
                                             em_cnat4=row["skill_4"])})
    by_id = {row["id"]: row for row in parameters}
    for row in db.find(t.CharacterSpecialOverrides, **filters):
        if row.id not in by_id:
            raise ValueError(f"unknown special override character_id={row.id}")
        overrides = dict(em_geo=row.geo, em_spattribute=row.attribute, em_spaticonid=row.icon_id,
                         em_spateffectid=row.effect_id)
        by_id[row.id]["special_override"] = {key: value for key, value in overrides.items() if value is not None}
    skills, effects, indexes = _read_libraries(db)
    # Keep legacy IDs readable for characters assigned before the editor was retired.
    levels = dict(db.fetch(t.Stars))
    levels.update(STAR_LEVELS)
    stars = [{"star_id": key, "star_level": level} for key, level in sorted(levels.items())]
    return (characters, parameters, skills, effects, stars, collections, awakening_rules(db)), indexes


def read(path):
    with core.connect(path) as db:
        return read_connection(db)


def model_rules(db):
    levels = dict(db.fetch(t.CharacterAppearances))
    profiles = {row.model_id: row.record() for row in db.find(t.BattleProfiles)}
    return levels, profiles


def read_catalog(path):
    with core.connect(path) as db:
        records, indexes = read_connection(db)
        return records, indexes, model_rules(db)


def evolution_routes(db):
    if not hasattr(db, "execute"):
        with core.connect(db) as conn:
            return evolution_routes(conn)
    return [(row[:4], row[4:]) for row in db.fetch(t.EvolutionRoutes)]


def evolution_recipes(db):
    recipes = {}
    r = t.EvolutionRecipes
    for book, model, slot, material, name in db.fetch(r, order_by=(r.book_no, r.model_id, r.slot_no)):
        items = recipes.setdefault((book, model), [])
        if slot != len(items) + 1:
            raise ValueError("missing evolution material slot")
        items.append((material, name))
    return recipes


def has_model(path, model_id):
    with core.connect(path) as db:
        return db.get(t.CharacterModels, model_id=model_id) is not None


def read_story_characters(path):
    with core.connect(path) as db:
        return [row.record() for row in db.find(t.StoryCharacters, order_by=(t.StoryCharacters.id,))]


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


def read_tutorials(path):
    with core.connect(path) as db:
        rows = [{"selection": selection, "character_id": character_id, "stories": []}
                for selection, character_id in db.fetch(t.TutorialSelections, order_by=(t.TutorialSelections.selection,))]
        by_selection = {row["selection"]: row for row in rows}
        stories = t.TutorialStories
        order = (stories.selection, stories.adv_part_id, stories.area_id)
        for selection, adv, area, top, start, end, home in db.fetch(stories, order_by=order):
            if selection not in by_selection:
                raise ValueError("orphan tutorial story")
            by_selection[selection]["stories"].append({
                "adv_part_id": adv, "area_id": area,
                "response": {"top_event_id": top, "start_event_id": start, "end_event_id": end,
                             "home_event_id": home, "area_id": area, "advPartId": adv}})
        return rows


def save_tutorials(path, rows):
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


def read_story_gifts(path):
    gift = t.StoryGiftDefinitions
    with core.connect(path) as db:
        return [row.record() for row in db.find(gift, order_by=(gift.adv_part_id, gift.event_type, gift.id))]


def save_story_gifts(path, rows):
    with core._write_transaction(path) as db:
        db.replace_all(t.StoryGiftDefinitions, (t.StoryGiftDefinitions(**row) for row in rows))


def _rule_rows(value, path=""):
    if isinstance(value, dict):
        yield path, "object", None
        for key, child in value.items():
            if not isinstance(key, str):
                raise ValueError("rule keys must be strings")
            segment = key.replace("~", "~0").replace("/", "~1")
            yield from _rule_rows(child, path + "/" + segment)
    elif isinstance(value, list):
        yield path, "array", None
        for index, child in enumerate(value):
            yield from _rule_rows(child, path + "/" + str(index))
    elif type(value) is bool:
        yield path, "boolean", int(value)
    elif type(value) is int and -(2 ** 63) <= value < 2 ** 63:
        yield path, "integer", value
    elif type(value) is float and math.isfinite(value):
        yield path, "real", value
    elif isinstance(value, str):
        yield path, "text", value
    elif value is None:
        yield path, "null", None
    else:
        raise ValueError("unsupported rule value")


def _decode_rule_rows(rows):
    entries = {}
    for path, kind, value in rows:
        if not isinstance(path, str) or (path and not path.startswith("/")):
            raise ValueError("invalid rule path")
        segments = []
        for segment in path.split("/")[1:]:
            decoded = segment.replace("~1", "/").replace("~0", "~")
            if decoded.replace("~", "~0").replace("/", "~1") != segment:
                raise ValueError("invalid rule path")
            segments.append(decoded)
        key = tuple(segments)
        if key in entries:
            raise ValueError("duplicate rule path")
        entries[key] = (kind, value)
    if () not in entries:
        raise ValueError("missing rule root")
    children = {}
    for key in entries:
        if key:
            if key[:-1] not in entries:
                raise ValueError("orphan rule path")
            children.setdefault(key[:-1], []).append(key[-1])

    def build(key):
        kind, value = entries[key]
        names = children.get(key, [])
        if kind == "object" and value is None:
            return {name: build(key + (name,)) for name in names}
        if kind == "array" and value is None:
            if sorted(names, key=lambda x: (len(x), x)) != [str(i) for i in range(len(names))]:
                raise ValueError("invalid rule array")
            return [build(key + (str(i),)) for i in range(len(names))]
        if names:
            raise ValueError("scalar rule has children")
        if kind == "boolean" and type(value) is int and value in (0, 1):
            return bool(value)
        if kind == "integer" and type(value) is int:
            return value
        if kind == "real" and type(value) is float and math.isfinite(value):
            return value
        if kind == "text" and isinstance(value, str):
            return value
        if kind == "null" and value is None:
            return None
        raise ValueError("invalid rule value")

    return build(())


def read_rules(path, domain):
    if domain not in _RULE_TABLES:
        raise ValueError("unknown rule domain")
    if not hasattr(path, "execute"):
        with core.connect(path) as db:
            return read_rules(db, domain)
    rows = path.find(_RULE_TABLES[domain])
    return _decode_rule_rows((row.path, row.kind, json.loads(row.value)) for row in rows)


def write_rules(db, domain, value):
    """Replace one rule set inside the caller's definition transaction."""
    if domain not in _RULE_TABLES:
        raise ValueError("unknown rule domain")
    model = _RULE_TABLES[domain]
    db.replace_all(model, (model(key, kind, json.dumps(item, ensure_ascii=False, allow_nan=False))
                           for key, kind, item in _rule_rows(value)))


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
