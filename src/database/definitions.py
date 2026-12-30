"""Semantic access to character, skill and star definitions."""

from pathlib import Path
import math
import json
from database import core
from database import definition_fields as fields


# 待核实映射。v8 的一星 ID 为 0，二星和三星仅在读取时补齐。
STAR_LEVELS = {0: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7}


_SQL = core.load_statements(Path(__file__).with_name("definition_statements.sql"))
_RULE_TABLES = frozenset(("commander_progression_rules", "character_progression_rules",
                          "character_synthesis_rules", "character_initial_values", "recovery_rules",
                          "economy_rules", "boss_combat_rules", "home_menu_rules"))


def _read_libraries(db):
    skills, effects = [], []
    for kind in ("skill", "special"):
        entries = db.execute(_SQL["select_" + ("skills" if kind == "skill" else "specials")])
        skills.extend({"id": row[0], "kind": kind, "name": row[1], "description": row[2],
                       "effect_id": row[3]} for row in entries)
        effect_fields = fields.SKILL if kind == "skill" else fields.SPECIAL
        effects.extend({"id": row[0], "kind": kind, "param": dict(zip(effect_fields, row[1:]))}
                       for row in db.execute(_SQL["select_" + kind + "_effects"]))
    indexes = {kind: [row[0] for row in db.execute(_SQL["select_" + kind + "_types"])]
               for kind in ("skill", "special")}
    return skills, effects, indexes


def insert_skill_with_effect(db, row, effect):
    kind = row.get("kind", "skill")
    columns = fields.SPECIAL if kind == "special" else fields.SKILL
    db.execute(_SQL[f"insert_{kind}_effect"], (effect["id"], *fields.values(columns, effect["param"])))
    db.execute(_SQL[f"insert_{kind}"], (row["id"], row["name"], row["description"], row["effect_id"]))


def read_client_symbols(path):
    with core.connect(path) as db:
        return db.execute(_SQL["select_client_symbols"]).fetchall()


def read_skill_library(path):
    with core.connect(path) as db:
        db.execute(_SQL["begin_read"])
        return _read_libraries(db)


def awakening_rules(db):
    rules = {}
    for kind, key, slot, name, level in db.execute(_SQL["awakening_rules"]):
        rules.setdefault((kind, key), {})[slot] = (name, level)
    return rules


def read_connection(db, *, character_id=None):
    """Read one admin detail or the full catalog with libraries in the same snapshot."""
    rows = db.execute(_SQL["select_characters"], (character_id,)).fetchall()
    if character_id is not None and not rows:
        raise LookupError("character not found")
    characters = [dict(zip(("id", "name", "model_id", "star_id", "awake_model_id", "costume_model_id"), row[:6]))
                  for row in rows]
    collections = [{"id": row[0], "collection_no": row[6]} for row in rows]
    parameters = []
    for row in db.execute(_SQL["select_parameters"], (character_id,)):
        param_end = 1 + len(fields.CHARACTER)
        awake_end = param_end + len(fields.AWAKE)
        param = dict(zip(fields.CHARACTER, row[1:param_end]))
        # StockChara stores the selected outfit per card. Only the wire format uses -1.
        param["costume_change_id"] = 0
        if type(param["has_description"]) is not int or param["has_description"] not in (0, 1):
            raise ValueError("invalid character description flag")
        param["has_description"] = bool(param["has_description"])
        awake = dict(zip(fields.AWAKE, row[param_end:awake_end]))
        if type(awake["lv_max"]) is not int or awake["lv_max"] not in (0, 1):
            raise ValueError("invalid awake maximum flag")
        awake["lv_max"] = bool(awake["lv_max"])
        parameters.append({"id": row[0], "param": param,
                           "awake_param": awake,
                           "skill_ids": dict(zip(("em_spat", "em_cnat", "em_cnat2",
                                                  "em_cnat3", "em_cnat4"), row[awake_end:]))})
    by_id = {row["id"]: row for row in parameters}
    for row in db.execute(_SQL["select_character_special_overrides"], (character_id,)):
        if row[0] not in by_id:
            raise ValueError(f"unknown special override character_id={row[0]}")
        by_id[row[0]]["special_override"] = {
            key: value for key, value in zip(
                ("em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"), row[1:])
            if value is not None}
    skills, effects, indexes = _read_libraries(db)
    # Keep legacy IDs readable for characters assigned before the editor was retired.
    levels = dict(db.execute(_SQL["select_stars"]))
    levels.update(STAR_LEVELS)
    stars = [{"star_id": key, "star_level": level} for key, level in sorted(levels.items())]
    return (characters, parameters, skills, effects, stars, collections, awakening_rules(db)), indexes


def read(path):
    with core.connect(path) as db:
        db.execute(_SQL["begin_read"])
        return read_connection(db)


def model_rules(db):
    levels = dict(db.execute(_SQL["appearance_levels"]))
    profiles = {model: dict(model_id=model, book_no=book, name=name, attribute=attribute, hp=hp, attack=attack)
                for model, book, name, attribute, hp, attack in db.execute(_SQL["battle_profiles"])}
    return levels, profiles


def read_catalog(path):
    with core.connect(path) as db:
        db.execute(_SQL["begin_read"])
        records, indexes = read_connection(db)
        return records, indexes, model_rules(db)


def evolution_routes(db):
    if not hasattr(db, "execute"):
        with core.connect(db) as conn:
            return evolution_routes(conn)
    return [(row[:4], row[4:]) for row in db.execute(_SQL["evolution_routes"])]


def evolution_recipes(db):
    recipes = {}
    for book, model, slot, material, name in db.execute(_SQL["evolution_recipes"]):
        items = recipes.setdefault((book, model), [])
        if slot != len(items) + 1:
            raise ValueError("missing evolution material slot")
        items.append((material, name))
    return recipes


def has_model(path, model_id):
    with core.connect(path) as db:
        return db.execute(_SQL["has_model"], (model_id,)).fetchone() is not None


def read_story_characters(path):
    with core.connect(path) as db:
        return [dict(zip(("id", "name", "model_id", "star_id"), row))
                for row in db.execute(_SQL["select_story_characters"])]


def save_story_character(path, row):
    if (not isinstance(row, dict) or set(row) != {"id", "name", "model_id", "star_id"}
            or type(row["id"]) is not int or row["id"] != 32000
            or not isinstance(row["name"], str) or not row["name"].strip()
            or type(row["model_id"]) is not int
            or type(row["star_id"]) is not int or not 0 <= row["star_id"] < 2 ** 31):
        raise ValueError("invalid story character definition")
    with core.connect(path) as db:
        db.execute(_SQL["begin_write"])
        with db:
            if db.execute(_SQL["has_model"], (row["model_id"],)).fetchone() is None:
                raise ValueError("invalid story character definition")
            db.execute(_SQL["upsert_story_character"],
                       (row["id"], row["name"], row["model_id"], row["star_id"]))


def read_tutorials(path):
    with core.connect(path) as db:
        db.execute(_SQL["begin_read"])
        rows = [{"selection": selection, "character_id": character_id, "stories": []}
                for selection, character_id in db.execute(_SQL["select_tutorial_selections"])]
        by_selection = {row["selection"]: row for row in rows}
        for selection, adv, area, top, start, end, home in db.execute(_SQL["select_tutorial_stories"]):
            if selection not in by_selection:
                raise ValueError("orphan tutorial story")
            by_selection[selection]["stories"].append({
                "adv_part_id": adv, "area_id": area,
                "response": {"top_event_id": top, "start_event_id": start, "end_event_id": end,
                             "home_event_id": home, "area_id": area, "advPartId": adv}})
        return rows


def save_tutorials(path, rows):
    with core.connect(path) as db, db:
        db.execute(_SQL["begin_write"])
        db.execute(_SQL["clear_tutorial_stories"])
        db.execute(_SQL["clear_tutorial_selections"])
        for row in rows:
            db.execute(_SQL["insert_tutorial_selection"], (row["selection"], row["character_id"]))
            for story in row["stories"]:
                response = story["response"]
                db.execute(_SQL["insert_tutorial_story"], (
                    row["selection"], story["adv_part_id"], story["area_id"],
                    response["top_event_id"], response["start_event_id"],
                    response["end_event_id"], response["home_event_id"]))


_STORY_GIFT_FIELDS = ("adv_part_id", "event_type", "id", "evolveitem_id", "evolveitem_num",
                      "evolveitem_icon", "ctgry_id", "price", "anitama", "title", "msg",
                      "evolveitem_name", "evolveitem_message")


def read_story_gifts(path):
    with core.connect(path) as db:
        return [dict(zip(_STORY_GIFT_FIELDS, row)) for row in db.execute(_SQL["select_story_gift_definitions"])]


def save_story_gifts(path, rows):
    with core.connect(path) as db:
        db.execute(_SQL["begin_write"])
        with db:
            db.execute(_SQL["clear_story_gift_definitions"])
            db.executemany(_SQL["insert_story_gift_definition"],
                           (tuple(row[field] for field in _STORY_GIFT_FIELDS) for row in rows))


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
    rows = path.execute(_SQL["select_" + domain])
    rows = ((key, kind, json.loads(value)) for key, kind, value in rows)
    return _decode_rule_rows(rows)


def write_rules(db, domain, value):
    """Replace one rule set inside the caller's definition transaction."""
    if domain not in _RULE_TABLES:
        raise ValueError("unknown rule domain")
    rows = [(key, kind, json.dumps(item, ensure_ascii=False, allow_nan=False))
            for key, kind, item in _rule_rows(value)]
    db.execute(_SQL["clear_" + domain])
    db.executemany(_SQL["insert_" + domain], rows)


def save_rules(path, domain, value):
    with core.connect(path) as db:
        db.execute(_SQL["begin_write"])
        with db:
            write_rules(db, domain, value)


def read_indexes(path):
    with core.connect(path) as db:
        return {kind: [row[0] for row in db.execute(_SQL["select_local_" + kind + "_types"])]
                for kind in ("skill", "special")}


def assign_specials(path, assignments):
    with core.connect(path) as db, db:
        for character_id, special_id in assignments:
            if (type(character_id) is not int or type(special_id) is not int
                    or db.execute(_SQL["has_special"], (special_id,)).fetchone() is None):
                raise ValueError("invalid special assignment")
            if db.execute(_SQL["update_character_special"],
                          (special_id, character_id)).rowcount != 1:
                raise ValueError(f"unknown character_id={character_id}")


def assign_local_special_types(path):
    """Replace only the old type-100 assignment; never modify explicit type overrides."""
    from game import puzzle_rules
    from game import character_definitions

    with core.connect(path) as db, db:
        db.execute(_SQL["begin_write"])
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
        for key, special_id in generated.items():
            skill = next(row for row in records[2] if row["id"] == special_id)
            effect = next(row for row in records[3] if row["id"] == special_id)
            db.execute(_SQL["insert_special"], (
                special_id, skill["name"], skill["description"], special_id))
            db.execute(_SQL["insert_special_effect"],
                       (special_id, *fields.values(fields.SPECIAL, effect["param"])))
        db.executemany(_SQL["update_character_special"], assignments)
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
        db.execute(_SQL["begin_write"])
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
        db.executemany(_SQL["update_local_ordinary_slots"], changes)
        return len(changes)
