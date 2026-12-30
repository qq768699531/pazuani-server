"""Validated management operations on the unified database."""

import decimal
import hashlib
import json
import math
import re
from dataclasses import dataclass

from sqlalchemy import String, and_, case, cast, func, or_, select

from database import tables, core, definition_fields, definitions as definition_database, gift_store
from database.inventory import check_grace_capacity
from database.mail import mail_details
from game import character_definitions, character_synthesis, numeric_rules, puzzle_rules, server_clock, skill_definitions

from .records import mail_record, validate_user_id


PAGE_SIZE = 50
CHARACTER_PAGE_SIZE = 10
STAR_PAGE_SIZE = 50
_RATES = ("em_hprate", "em_atrate", "em_rerate", "em_defrate")
_STATISTICS = ("em_hpmini", "em_hpmax", "em_atmini", "em_atmax", "em_remini", "em_remax", "em_maxlv",
               *_RATES, "cost")
_AWAKE_DEFAULTS = ("hp_up", "atk_up", "rec_up", "lv", "cost")


def _revision(row, parameter, collection, grace_max=None):
    value = [row["name"], row["star_id"], parameter["param"]["em_attribute"],
             parameter["skill_ids"], parameter.get("special_override"),
             collection["collection_no"], grace_max]
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _grace_max(db, identifier):
    row = db.fetch(
              tables.CharacterGraceCapabilities, tables.CharacterGraceCapabilities.max_slots, char_id=identifier).fetchone()
    return None if row is None else row[0]


def _statistics(parameter):
    return {key: str(parameter["param"][key]) for key in _STATISTICS}


def _statistics_revision(values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode("ascii")).hexdigest()


def _protocol_number(value):
    if (not isinstance(value, str) or len(value) > 64
            or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", value)):
        raise ValueError("invalid protocol number")
    try:
        number = float(value)
        if not math.isfinite(number) or (number == 0 and decimal.Decimal(value) != 0):
            raise ValueError("protocol number out of range")
    except (OverflowError, decimal.InvalidOperation):
        raise ValueError("protocol number out of range") from None
    return 0.0 if number == 0 else number


def _initial_values(character, parameter):
    return {"model_id": str(character["model_id"]),
            **{key: str(parameter["awake_param"][key]) for key in _AWAKE_DEFAULTS}}


def _initial_revision(character, parameter):
    return hashlib.sha256(json.dumps([character["model_id"], parameter["awake_param"]],
                                     sort_keys=True, allow_nan=False).encode("ascii")).hexdigest()


@dataclass(frozen=True, slots=True)
class CharacterListing:
    id: int
    name: str
    star_id: int
    star_level: int
    attribute: int
    special_id: int
    skill_1: int
    skill_2: int
    skill_3: int
    skill_4: int
    geo: int | None
    special_attribute: int | None
    icon_id: int | None
    effect_id: int | None
    collection_no: int
    max_slots: int | None

    def summary(self):
        skills = dict(em_spat=self.special_id, em_cnat=self.skill_1, em_cnat2=self.skill_2,
                      em_cnat3=self.skill_3, em_cnat4=self.skill_4)
        parameter = dict(param={"em_attribute": self.attribute}, skill_ids=skills)
        override = dict(em_geo=self.geo, em_spattribute=self.special_attribute,
                        em_spaticonid=self.icon_id, em_spateffectid=self.effect_id)
        if values := {k: v for k, v in override.items() if v is not None}:
            parameter["special_override"] = values
        result = dict(id=self.id, name=self.name, star_id=self.star_id, star_level=self.star_level,
                      attribute=self.attribute, collection_no=self.collection_no)
        result["revision"] = _revision(result, parameter, result, self.max_slots)
        return result


def _list_page(db, query, model, sorts, sort, desc, page, size):
    if sort not in sorts:
        raise ValueError("invalid sort")
    # 总数和当前页使用同一组筛选条件。即使页码越界，左连接也能返回总数。
    filtered = query.cte("filtered")
    key = filtered.c[sort]
    if sort == "name":
        key = func.lower(key)
    order = (key.desc() if desc else key, filtered.c[0])
    numbered = select(filtered, func.row_number().over(order_by=order).label("position")).cte("numbered")
    totals = select(func.count().label("total")).select_from(filtered).subquery()
    bounds = numbered.c.position.between((page - 1) * size + 1, page * size)
    statement = (select(totals.c.total, *(numbered.c[key] for key in filtered.c.keys()))
                 .select_from(totals).outerjoin(numbered, bounds).order_by(numbered.c.position))
    rows = db.execute(statement).fetchall()
    return rows[0][0], [model(*row[1:]) for row in rows if row[1] is not None]


def _range(query, column, low, high):
    if low is not None:
        query = query.where(column >= low)
    if high is not None:
        query = query.where(column <= high)
    return query


def _characters(search, excluded, attribute, star_level):
    c, p, k = tables.Characters, tables.CharacterParameters, tables.CharacterSkills
    s, o, g = tables.Stars, tables.CharacterSpecialOverrides, tables.CharacterGraceCapabilities
    level = case(definition_database.STAR_LEVELS, value=c.star_id, else_=s.star_level)
    query = (select(c.id, c.name, c.star_id, level.label("star_level"), p.em_attribute.label("attribute"),
                    k.special_id, k.skill_1, k.skill_2, k.skill_3, k.skill_4, o.geo,
                    o.attribute.label("special_attribute"), o.icon_id, o.effect_id, c.collection_no, g.max_slots)
             .select_from(c).join(p, p.id == c.id).join(k, k.id == c.id).outerjoin(s, s.star_id == c.star_id)
             .outerjoin(o, o.id == c.id).outerjoin(g, g.char_id == c.id))
    if search:
        number = search.strip().casefold().removeprefix("no.").strip()
        query = query.where(or_(func.instr(func.lower(c.name), func.lower(search)) > 0,
                                cast(c.id, String) == search, cast(c.collection_no, String) == number))
    if excluded:
        query = query.where(c.id.not_in(list(excluded)))
    if attribute is not None:
        query = query.where(p.em_attribute == attribute)
    if star_level is not None:
        query = query.where(level == star_level)
    return query


def list_characters(path, search, page, excluded=(), page_size=CHARACTER_PAGE_SIZE, *,
                    sort="id", desc=False, attribute=None, star_level=None,
                    id_min=None, id_max=None, collection_no_min=None, collection_no_max=None):
    if (not isinstance(search, str) or len(search) > 100
            or type(page) is not int or not 1 <= page <= 2 ** 31):
        raise ValueError("invalid search or page")
    with core.connect(path) as db:
        query = _characters(search, excluded, attribute, star_level)
        query = _range(query, tables.Characters.id, id_min, id_max)
        query = _range(query, tables.Characters.collection_no, collection_no_min, collection_no_max)
        total, rows = _list_page(db, query, CharacterListing,
                                 {"id", "name", "collection_no", "attribute", "star_level"},
                                 sort, desc, page, page_size)
        return {"total": total, "page": page, "page_size": page_size,
                "characters": [row.summary() for row in rows]}


def _available_skill(raw, indexes):
    return type(raw) is int and 1 <= raw <= len(puzzle_rules.SKILL_NAMES) and raw - 1 in indexes["skill"]


def character_detail(path, character_id, *, form=False):
    if type(character_id) is not int or character_id < 0:
        raise ValueError("invalid character id")
    with core.connect(path) as db:
        records, indexes = definition_database.read_connection(db, character_id=character_id)
        grace_max = _grace_max(db, character_id)
    catalog = character_definitions.parse(*records, indexes=indexes)
    if character_id not in catalog:
        raise LookupError("character not found")
    row = catalog[character_id]
    parameter = next(item for item in records[1] if item["id"] == character_id)
    character = next(item for item in records[0] if item["id"] == character_id)
    collection = next(item for item in records[5] if item["id"] == character_id)
    if form:
        return _form(character, parameter, collection, grace_max, row)
    skills = skill_definitions.parse(records[2], records[3], indexes)
    choices = []
    for identifier, skill in skills.items():
        if skill["kind"] == "skill":
            raw = skill["param"]["em_cnattypeid"]
            choices.append({"id": identifier, "name": skill["param"]["em_cnatname"],
                            "description": skill["param"]["em_cnatinst"],
                            "type_index": None if raw in (0, 10000) else raw - 1,
                            "selectable": _available_skill(raw, indexes)})
    return {
        "id": character_id, "name": row["name"], "model_id": row["model_id"],
        "revision": _revision(character, parameter, collection, grace_max),
        "statistics": _statistics(parameter),
        "statistics_revision": _statistics_revision(_statistics(parameter)),
        "initial_values": _initial_values(character, parameter),
        "initial_revision": _initial_revision(character, parameter),
        "awake_model_id": character["awake_model_id"],
        "costume_model_id": character["costume_model_id"],
        "grace_max": grace_max,
        "star_id": row["star_id"], "star_level": row["star_level"],
        "collection_no": row["collection_no"],
        "stars": stars(),
        "attribute": row["param"]["em_attribute"], "skill_ids": parameter["skill_ids"],
        "skill_choices": choices, "skill_types": indexes["skill"],
        "special_rules": puzzle_rules.special_rules(),
        "special_types": indexes["special"], "special": row["param"]["em_spat"],
        "preview": {"portrait": None, "avatar": None, "special_icon": None},
    }


def _stat_values(changes):
    values = {}
    for key, value in changes.items():
        if key in _RATES:
            number = _protocol_number(value)
            if not -1e308 <= number <= 1e308:
                raise ValueError("character statistic out of range")
            values[key] = number
            continue
        if (not isinstance(value, str) or len(value) > 20
                or not value.isascii() or not value.lstrip("-").isdecimal()
                or value.count("-") > 1 or ("-" in value and not value.startswith("-"))):
            raise ValueError("invalid character statistic")
        number = int(value)
        limit = 2 ** (63 if key in ("em_hpmini", "em_hpmax") else 31)
        if not -limit <= number < limit:
            raise ValueError("character statistic out of range")
        values[key] = number
    return values


def _initial_changes(changes):
    values = {}
    for key, value in changes.items():
        if key == "costume_model_id" and value is None:
            values[key] = None
            continue
        if not isinstance(value, str) or len(value) > 10 or not re.fullmatch(r"[0-9]+", value):
            raise ValueError("invalid character initial value")
        number = int(value)
        if number >= 2 ** 31:
            raise ValueError("character initial value out of range")
        values[key] = number
    return values


def _apply_statistics(reader, identifier, parameter, values):
    if "em_maxlv" in values and values["em_maxlv"] != parameter["param"]["em_maxlv"]:
        maximum = values["em_maxlv"]
        if not 1 <= maximum <= 10000:
            raise ValueError("character level cap must be between 1 and 10000")
        if maximum < parameter["param"]["em_maxlv"]:
            gift_store.check_scheduled_rewards(reader, identifier, server_clock.unix_seconds(),
                                               maximum=maximum)
        progression = numeric_rules.load_character_progression(reader)
        initial = character_definitions.values(reader)
        if maximum < max(progression["initial_level"], initial["initial_level"]):
            raise ValueError("character level cap is below the initial level")
        numeric_rules.character_max_level(progression, maximum, progression["breakthrough"]["max_tier"])
        numeric_rules.character_cumulative_experience_for_level(maximum + 1, progression, maximum + 1)
    param = parameter["param"]
    if "em_hpmini" in values and param["em_hpnow"] == param["em_hpmini"]:
        param["em_hpnow"] = values["em_hpmini"]
    param.update(values)


def _has_history():
    sources = (tables.PlayerSaves, tables.CharacterInstances, tables.CharacterInstanceNodes,
               tables.CharacterSettings, tables.GachaDraws, tables.GachaResultNodes, tables.StarterSelections,
               tables.TutorialMissionEnemies)
    slots = tables.CharacterFormationSlots
    return select(or_(*(select(model).exists() for model in sources),
                      select(slots.char_id).where(slots.char_id.is_not(None)).exists()))


def _orphaned_model(model, identifier):
    story, models = tables.StoryCharacters, tables.CharacterModels
    return select(select(story.id).where(story.model_id == model).exists()
                  & ~select(models.id).where(models.id != identifier, models.model_id == model).exists())


def _save_statistics(db, identifier, param):
    db.change(tables.CharacterParameters, {key: param[key] for key in (*_STATISTICS, "em_hpnow")}, id=identifier)


def _apply_initial(db, identifier, character, parameter, values, characters):
    if "model_id" in values and values["model_id"] != character["model_id"]:
        model = values["model_id"]
        if model == 0 or not any(row["model_id"] == model for row in characters):
            raise ValueError("model must be used by an existing character")
        if db.execute(_has_history()).fetchone()[0]:
            raise ValueError("model cannot be changed while player data or draw history exists")
        if db.execute(_orphaned_model(character['model_id'], identifier)).fetchone()[0]:
            raise ValueError("model is referenced by a story character")
        character["model_id"] = model
        parameter["param"]["model_id"] = model
    if "awake_model_id" in values:
        character["awake_model_id"] = parameter["awake_param"]["awake_model_id"] = values["awake_model_id"]
    if "costume_model_id" in values:
        character["costume_model_id"] = values["costume_model_id"]
    if "lv" in values:
        maximum = character_synthesis.load_rules(db)["awakening_max_level"]
        if values["lv"] > maximum:
            raise ValueError("initial awakening level exceeds the configured maximum")
        parameter["awake_param"]["lv_max"] = values["lv"] == maximum
    parameter["awake_param"].update({key: value for key, value in values.items()
                                     if key in _AWAKE_DEFAULTS})


def _save_initial(db, identifier, character, parameter):
    db.change(
        tables.CharacterModels,
        dict(model_id=character['model_id'], awake_model_id=character['awake_model_id'], costume_model_id=character['costume_model_id']),
        id=identifier)
    awake = parameter["awake_param"]
    db.change(tables.CharacterParameters, dict(awake_hp_up=awake["hp_up"], awake_atk_up=awake["atk_up"],
                                               awake_rec_up=awake["rec_up"], awake_lv=awake["lv"],
                                               awake_cost=awake["cost"], awake_lv_max=int(awake["lv_max"])),
              id=identifier)


def _save_character(db, change, identifier, grace_values, row, parameter, collection):
    _save_overrides(db, change, identifier, grace_values, parameter)
    db.change(
        tables.Characters,
        dict(name=row['name'], star_id=row['star_id'], collection_no=collection['collection_no']), id=identifier)
    db.change(
        tables.CharacterParameters,
        dict(em_attribute=parameter['param']['em_attribute'], em_grace_max=parameter['param']['em_grace_max']),
        id=identifier)
    db.change(
        tables.CharacterSkills,
        dict(skill_1=parameter['skill_ids']['em_cnat'], skill_2=parameter['skill_ids']['em_cnat2'], skill_3=parameter['skill_ids']['em_cnat3'], skill_4=parameter['skill_ids']['em_cnat4']),
        id=identifier)


def _published_catalog(db, catalog):
    rules = definition_database.model_rules(db.reader())
    return character_definitions.apply_model_rules(catalog, rules)


def _statistics_catalog(db, identifier):
    # The published catalog is rebuilt from one snapshot after locking the row
    # we actually edit. No earlier snapshot reads in this transaction.
    if db.fetch(tables.CharacterParameters, tables.CharacterParameters.id, id=identifier).fetchone() is None:
        raise LookupError("character not found")
    return definition_database.read_connection(db.reader())


def update_character_statistics(path, identifier, changes, expected):
    if (type(identifier) is not int or not 0 <= identifier < 2 ** 31
            or not isinstance(changes, dict) or not changes
            or not set(changes) <= set(_STATISTICS) or not isinstance(expected, str)):
        raise ValueError("invalid character statistics")
    values = _stat_values(changes)
    with core.connect(path) as db, db:
        db.begin(write=True)
        reader = db.reader(shared=True)
        if "em_maxlv" in values:
            # Match the grant path: pin the campaign revision before the catalog.
            gift_store.revision(reader)
        records, indexes = _statistics_catalog(db, identifier)
        parameter = next((row for row in records[1] if row["id"] == identifier), None)
        if parameter is None:
            raise LookupError("character not found")
        if _statistics_revision(_statistics(parameter)) != expected:
            raise ValueError("character statistics changed since they were loaded")
        _apply_statistics(reader, identifier, parameter, values)
        catalog = character_definitions.parse(*records, indexes=indexes)
        _save_statistics(db, identifier, parameter["param"])
        result = _statistics(parameter)
        return _published_catalog(db, catalog), {"values": result, "revision": _statistics_revision(result)}


def update_character_initial_values(path, identifier, changes, expected):
    if (type(identifier) is not int or not 0 <= identifier < 2 ** 31
            or not isinstance(changes, dict) or not changes
            or not set(changes) <= {"model_id", *_AWAKE_DEFAULTS} or not isinstance(expected, str)):
        raise ValueError("invalid character initial values")
    values = _initial_changes(changes)
    with core.connect(path) as db, db:
        db.begin(write=True)
        records, indexes = definition_database.read_connection(db)
        character = next((row for row in records[0] if row["id"] == identifier), None)
        if character is None:
            raise LookupError("character not found")
        parameter = next(row for row in records[1] if row["id"] == identifier)
        if _initial_revision(character, parameter) != expected:
            raise ValueError("character initial values changed since they were loaded")
        _apply_initial(db, identifier, character, parameter, values, records[0])
        catalog = character_definitions.parse(*records, indexes=indexes)
        _save_initial(db, identifier, character, parameter)
        result = {"values": _initial_values(character, parameter),
                  "revision": _initial_revision(character, parameter)}
        return _published_catalog(db, catalog), result


def _apply_character_fields(db, change, identifier, grace_values, collection, row, parameter):
    if "grace_max" in change:
        maximum = change["grace_max"]
        if maximum is not None and (type(maximum) is not int or not 0 <= maximum <= 2):
            raise ValueError("invalid grace capability")
        check_grace_capacity(db, identifier, maximum or 0)
        grace_values[identifier] = maximum
        parameter["param"]["em_grace_max"] = maximum or 0
    if "collection_no" in change:
        number = change["collection_no"]
        if type(number) is not int or not 0 <= number < 2 ** 31:
            raise ValueError("invalid collection number")
        if number != collection["collection_no"] and not gift_store.valid_collection_number(number):
            gift_store.check_scheduled_rewards(db.reader(shared=True), identifier,
                                               server_clock.unix_seconds(), collection_no=number)
        collection["collection_no"] = number
        parameter["param"]["book_no"] = number
    if "name" in change:
        name = change["name"]
        if (not isinstance(name, str) or not name.strip() or len(name) > 100
                or any(ord(char) < 32 or ord(char) == 127 for char in name)):
            raise ValueError("invalid character name")
        row["name"] = name
        parameter["param"]["em_name"] = name
    if "attribute" in change:
        attribute = change["attribute"]
        if type(attribute) is not int or attribute not in range(5):
            raise ValueError("invalid character attribute")
        parameter["param"]["em_attribute"] = attribute
    if "star_id" in change:
        star_id = change["star_id"]
        if type(star_id) is not int or star_id not in definition_database.STAR_LEVELS:
            raise ValueError("star definition is not defined")
        if star_id != row["star_id"]:
            # read_connection already locked the definitions. The first consistent
            # read sees all grants committed before that lock, including storage.
            owners = db.reader().execute(select(func.count(tables.CharacterInstances.user_id.distinct()))
                           .where(tables.CharacterInstances.char_id == identifier)).fetchone()[0]
            if owners:
                raise ValueError(f"武将 {identifier} 仍由 {owners} 名玩家持有，不能更改星级")
        row["star_id"] = star_id
        parameter["param"]["rarity_id"] = star_id


def _apply_character_skills(change, skills, indexes, parameter):
    for key, field in (("skill_1", "em_cnat"), ("skill_2", "em_cnat2"),
                       ("skill_3", "em_cnat3"), ("skill_4", "em_cnat4")):
        if key not in change:
            continue
        skill_id = change[key]
        skill = skills.get(skill_id) if type(skill_id) is int else None
        if (skill is None or skill["kind"] != "skill"
                or not _available_skill(skill["param"]["em_cnattypeid"], indexes)):
            raise ValueError("ordinary skill is not available")
        parameter["skill_ids"][field] = skill_id
    if "special" in change:
        special = change["special"]
        fields = {"em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"}
        if (not isinstance(special, dict) or not special or not set(special) <= fields
                or any(type(value) is not int or not -(2 ** 31) <= value < 2 ** 31
                       for value in special.values())
                or ("em_geo" in special and special["em_geo"] - 1 not in indexes["special"])):
            raise ValueError("invalid special fields")
        override = parameter.setdefault("special_override", {})
        override.update(special)


def _save_overrides(db, change, identifier, grace_values, parameter):
    if "grace_max" in change:
        maximum = grace_values[identifier]
        if maximum is None:
            db.remove(tables.CharacterGraceCapabilities, char_id=identifier)
        else:
            db.sync(tables.CharacterGraceCapabilities(identifier, maximum))
    if "special" in change:
        override = parameter["special_override"]
        db.sync(tables.CharacterSpecialOverrides(
            identifier, *(override.get(key) for key in
                          ("em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"))))


_SPECIAL = ("em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid")
_SLOTS = ("em_cnat", "em_cnat2", "em_cnat3", "em_cnat4")


def _form(row, parameter, collection, grace, parsed):
    special = parsed["param"]["em_spat"]
    data = dict(name=row["name"], star_id=str(row["star_id"]), collection_no=str(collection["collection_no"]),
                attribute=str(parameter["param"]["em_attribute"]), grace_max=None if grace is None else str(grace),
                model_id=str(row["model_id"]), awake_model_id=str(row["awake_model_id"]),
                costume_model_id=None if row["costume_model_id"] is None else str(row["costume_model_id"]),
                **_statistics(parameter))
    data.update({f"skill_{i}": str(parameter["skill_ids"][key]) for i, key in enumerate(_SLOTS, 1)})
    data.update({key: str(special[key]) for key in _SPECIAL})
    data.update({"awake_" + key: str(parameter["awake_param"][key]) for key in _AWAKE_DEFAULTS})
    revision = [data, _revision(row, parameter, collection, grace), _initial_revision(row, parameter)]
    data["form_revision"] = hashlib.sha256(json.dumps(revision, sort_keys=True).encode()).hexdigest()
    return data


def update_character_form(path, identifier, changes, expected):
    from game.character_collection import is_artwork_only

    if (type(identifier) is not int or not 0 <= identifier < 2 ** 31 or not isinstance(expected, str)
            or not isinstance(changes, dict) or not changes):
        raise ValueError("invalid character form")
    basic, initial, stats, special = {}, {}, {}, {}
    for key, value in changes.items():
        if key == "name" or (key == "grace_max" and value is None):
            basic[key] = value
        elif key in ("model_id", "awake_model_id", "costume_model_id"):
            initial[key] = value
        elif not isinstance(value, str):
            raise ValueError("invalid character field")
        elif key in _STATISTICS:
            stats[key] = value
        elif key in {"awake_" + k for k in _AWAKE_DEFAULTS}:
            initial[key.removeprefix("awake_")] = value
        elif key in (*_SPECIAL, "skill_1", "skill_2", "skill_3", "skill_4",
                     "attribute", "grace_max", "star_id", "collection_no") and re.fullmatch(r"-?[0-9]{1,10}", value):
            (special if key in _SPECIAL else basic)[key] = int(value)
        else:
            raise ValueError("unknown or invalid character field")
    if special:
        basic["special"] = special
    stats, initial = _stat_values(stats), _initial_changes(initial)
    with core.connect(path) as db, db:
        db.begin(write=True)
        reader = db.reader(shared=True)
        if basic.get("collection_no") == 0 or "em_maxlv" in stats:
            gift_store.revision(reader)
        records, indexes = definition_database.read_connection(db)
        catalog = character_definitions.parse(*records, indexes=indexes)
        if identifier not in catalog or is_artwork_only(identifier, catalog[identifier]):
            raise ValueError("not an editable character")
        row, parameter, collection = (next(r for r in records[i] if r["id"] == identifier) for i in (0, 1, 5))
        grace = {identifier: _grace_max(db, identifier)}
        current = _form(row, parameter, collection, grace[identifier], catalog[identifier])
        if current["form_revision"] != expected:
            raise ValueError("character changed since it was loaded")
        if basic:
            _apply_character_fields(db, basic, identifier, grace, collection, row, parameter)
            _apply_character_skills(basic, skill_definitions.parse(records[2], records[3], indexes), indexes, parameter)
        if stats:
            _apply_statistics(reader, identifier, parameter, stats)
        if initial:
            _apply_initial(db, identifier, row, parameter, initial, records[0])
        catalog = character_definitions.parse(*records, indexes=indexes)
        if basic:
            _save_character(db, basic, identifier, grace, row, parameter, collection)
        if stats:
            _save_statistics(db, identifier, parameter["param"])
        if initial:
            _save_initial(db, identifier, row, parameter)
        return _published_catalog(db, catalog), {"updated": 1}


def update_characters(path, changes):
    if not isinstance(changes, list) or not 1 <= len(changes) <= 100:
        raise ValueError("provide between 1 and 100 character changes")
    seen = set()
    with core.connect(path) as db, db:
        db.begin(write=True)
        if any(isinstance(change, dict) and change.get("collection_no") == 0 for change in changes):
            # Lock the revision before definitions, in the same order as claims.
            gift_store.revision(db.reader(shared=True))
        records, indexes = definition_database.read_connection(db)
        catalog = character_definitions.parse(*records, indexes=indexes)
        characters = {row["id"]: row for row in records[0]}
        parameters = {row["id"]: row for row in records[1]}
        collections = {row["id"]: row for row in records[5]}
        grace_values = {}
        skills = skill_definitions.parse(records[2], records[3], indexes)
        for change in changes:
            if (not isinstance(change, dict) or "id" not in change
                    or not set(change) <= {"id", "expected", "name", "star_id", "attribute",
                                           "skill_1", "skill_2", "skill_3", "skill_4", "special",
                                           "collection_no", "grace_max"}
                    or not set(change) & {"name", "star_id", "attribute", "skill_1", "skill_2",
                                          "skill_3", "skill_4", "special", "collection_no",
                                          "grace_max"}
                    or type(change["id"]) is not int
                    or change["id"] in seen):
                raise ValueError("invalid or duplicate character change")
            identifier = change["id"]
            seen.add(identifier)
            if identifier not in catalog:
                raise LookupError("character not found")
            row, parameter, collection = characters[identifier], parameters[identifier], collections[identifier]
            grace_values[identifier] = _grace_max(db, identifier)
            if "expected" in change and change["expected"] != _revision(
                    row, parameter, collection, grace_values[identifier]):
                raise ValueError("character changed since it was loaded")
            _apply_character_fields(db, change, identifier, grace_values, collection, row, parameter)
            _apply_character_skills(change, skills, indexes, parameter)
        catalog = character_definitions.parse(*records, indexes=indexes)
        for change in changes:
            if "collection_no" in change:
                db.change(tables.Characters, dict(collection_no=-change['id'] - 1), id=change['id'])
        for change in changes:
            identifier = change["id"]
            row, parameter, collection = characters[identifier], parameters[identifier], collections[identifier]
            _save_character(db, change, identifier, grace_values, row, parameter, collection)
        revisions = {key: _revision(characters[key], parameters[key], collections[key], grace_values[key])
                     for key in seen}
        return _published_catalog(db, catalog), revisions


def list_players(path, search, page, page_size=PAGE_SIZE, *,
                 sort="user_id", desc=False, character_id=None, character_id_min=None, character_id_max=None):
    if (not isinstance(search, str) or len(search) > 100
            or type(page) is not int or not 1 <= page <= 2 ** 31):
        raise ValueError("invalid search or page")
    with core.connect(path) as db:
        player = tables.PlayerSaves
        query = _range(select(player), player.character_id, character_id_min, character_id_max)
        if search:
            query = query.where(func.instr(func.lower(player.user_id), func.lower(search)) > 0)
        if character_id is not None:
            query = query.where(player.character_id == character_id)
        total, rows = _list_page(db, query, player, {"user_id", "character_id"}, sort, desc, page, page_size)
        return {"total": total, "page": page, "page_size": page_size,
                "players": [row.record() for row in rows]}


def _player_items(user):
    item, master = tables.PlayerItems, tables.ItemMaster
    return (select(item.item_id, func.coalesce(master.name, item.name), item.num).select_from(item)
            .outerjoin(master, and_(master.item_id == item.item_id, master.use_item_id == item.use_item_id))
            .where(item.user_id == user).order_by(item.item_id).limit(200))


def player_detail(path, user_id):
    validate_user_id(user_id)
    with core.connect(path) as db:
        player = db.get(tables.PlayerSaves, user_id=user_id)
        if player is None:
            raise LookupError("player not found")
        wallet = db.fetch(
                     tables.PlayerWallets, tables.PlayerWallets.money, tables.PlayerWallets.anitama,
                     user_id=user_id).fetchone()
        items = db.execute(_player_items(user_id)).fetchall()
        mails = db.execute(mail_details(user_id)).fetchall()
        return {
            **player.record(),
            "wallet": None if wallet is None else {"money": wallet[0], "anitama": wallet[1]},
            "items": [{"id": row[0], "name": row[1], "quantity": row[2]} for row in items],
            "mail": [{"uid": row[0], **mail_record(row[1:])} for row in mails],
        }


def _update_items(db, user_id, changes):
    items = changes["items"]
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        raise ValueError("invalid item changes")
    seen = set()
    for item in items:
        if (not isinstance(item, dict) or set(item) != {"id", "quantity", "expected"}
                or type(item["id"]) is not int or not -(2 ** 31) <= item["id"] < 2 ** 31
                or type(item["quantity"]) is not int or not 0 <= item["quantity"] < 2 ** 31
                or type(item["expected"]) is not int or not 0 <= item["expected"] < 2 ** 31
                or item["id"] in seen):
            raise ValueError("invalid item change")
        seen.add(item["id"])
        previous = db.fetch(tables.PlayerItems, tables.PlayerItems.num, user_id=user_id, item_id=item['id']).fetchone()
        if previous is None:
            raise LookupError("player item not found")
        if previous[0] != item["expected"]:
            raise ValueError("player item changed since it was loaded")
        if db.change(tables.PlayerItems, dict(num=item['quantity']), user_id=user_id, item_id=item['id']).rowcount != 1:
            raise LookupError("player item not found")


def update_player(path, user_id, changes):
    validate_user_id(user_id)
    if not isinstance(changes, dict) or not changes or not set(changes) <= {"wallet", "items"}:
        raise ValueError("invalid player changes")
    with core.connect(path) as db, db:
        db.begin(write=True)
        if db.fetch(tables.PlayerSaves, user_id=user_id).fetchone() is None:
            raise LookupError("player not found")
        if "wallet" in changes:
            wallet = changes["wallet"]
            if (not isinstance(wallet, dict) or set(wallet) != {"money", "anitama", "expected"}
                    or any(type(wallet[key]) is not int or not 0 <= wallet[key] < 2 ** 31
                           for key in ("money", "anitama"))):
                raise ValueError("invalid wallet")
            previous = db.fetch(
                        tables.PlayerWallets, tables.PlayerWallets.money, tables.PlayerWallets.anitama,
                        user_id=user_id).fetchone()
            expected = wallet["expected"]
            if previous is None:
                raise LookupError("wallet not found")
            if (not isinstance(expected, dict) or set(expected) != {"money", "anitama"}
                                          or any(type(value) is not int or not 0 <= value < 2 ** 31
                                                 for value in expected.values())):
                raise ValueError("invalid expected wallet")
            if previous != (expected["money"], expected["anitama"]):
                raise ValueError("wallet changed since it was loaded")
            db.change(
                tables.PlayerWallets, dict(money=wallet['money'], anitama=wallet['anitama']), user_id=user_id)
        if "items" in changes:
            _update_items(db, user_id, changes)


def stars():
    return [{"star_id": key, "star_level": level}
            for key, level in definition_database.STAR_LEVELS.items()]


def list_stars(search, page):
    if (not isinstance(search, str) or len(search) > 100
            or type(page) is not int or not 1 <= page <= 2 ** 31):
        raise ValueError("invalid search or page")
    rows = [row for row in stars() if not search or search in (str(row["star_id"]), str(row["star_level"]))]
    start = (page - 1) * STAR_PAGE_SIZE
    return {"total": len(rows), "page": page, "page_size": STAR_PAGE_SIZE,
            "stars": rows[start:start + STAR_PAGE_SIZE]}


def star_definition(star_id):
    if type(star_id) is not int or not 0 <= star_id < 2 ** 31:
        raise ValueError("invalid star id")
    if star_id not in definition_database.STAR_LEVELS:
        raise LookupError("star definition not found")
    return {"star_id": star_id, "star_level": definition_database.STAR_LEVELS[star_id]}


def _skill_revision(row, effects):
    effect = effects[row["effect_id"]]
    return hashlib.sha256(json.dumps([row, effect], sort_keys=True,
                                     ensure_ascii=True).encode("ascii")).hexdigest()


def _effect_revision(effect):
    return hashlib.sha256(json.dumps(effect, sort_keys=True, ensure_ascii=True,
                                     allow_nan=False).encode("ascii")).hexdigest()


def resource_ids(path, kind):
    model, special = tables.CharacterModels.model_id, tables.SpecialTypes.type_index
    statement = {"model": select(model).where(model.between(1, 2147483647)).distinct(),
                 "special": select(special + 1).where(special.between(0, 19))}[kind]
    with core.connect(path) as db:
        return {row[0] for row in db.execute(statement)}


def _missing_skills(skills, effects, indexes):
    linked = {row["effect_id"] for row in skills if row["kind"] == "skill"}
    configured = {effect["param"]["em_cnattypeid"] - 1 for effect in effects
                  if effect["kind"] == "skill" and effect["id"] in linked}
    return sorted(set(indexes["skill"]).intersection(range(len(puzzle_rules.SKILL_NAMES))) - configured)


# Administrative labels describe mechanics, even when the skill preset uses a named ability.
_TYPE_LABELS = {
    4: "総大将の攻撃強化", 5: "敵総大将からの被ダメージ軽減", 6: "助っ人の攻撃強化",
    8: "素材ドロップ増加", 9: "千両箱ドロップ増加", 10: "回復量増加", 11: "敵の初回攻撃遅延",
    12: "総大将の捕獲率上昇", 13: "攻撃回避", 20: "獲得経験値増加", 21: "妖魔符ドロップ増加",
    22: "残り体力低下時の攻撃強化", 24: "通常攻撃の全体化", 26: "敵の攻撃カウント増加",
    27: "通常攻撃の二回化", 28: "一撃必殺", 29: "敵カウント1時の攻撃強化",
    32: "消去色数による全体強化", 34: "総大将以外の必殺技", 35: "ターン経過で自身強化",
    38: "敵属性特攻", 40: "遭遇率補正", 41: "同時消去で自身強化", 48: "未消去時軽減",
    50: "HP増加分による攻撃強化", 61: "同時消去で軽減", 63: "ターン消去数で自身強化",
    65: "ターン消去数で軽減", 67: "ターン消去数で属性強化", 69: "味方全員の必殺技",
    70: "敵カウント減少時の攻撃強化", 71: "ターン消去数で全体強化", 72: "ターン経過で属性強化",
    73: "連激数による段階強化", 74: "消去色数による段階強化", 76: "回復力の攻撃力加算",
    78: "会心攻撃", 82: "同時消去数による段階強化", 83: "合計消去数による段階強化",
    102: "総大将条件解除", 108: "探索歩数追加", 110: "毒床ダメージ軽減", 111: "溶岩床ダメージ軽減",
    119: "総大将条件解除と能力補正", 124: "複数色の合計消去で強化",
}


def _type_rows(db, indexes):
    labels = {row.type_index: (row.name, row.description)
              for row in db.find(tables.SkillTypeLabels)}
    rows = []
    for index in indexes:
        default = _TYPE_LABELS.get(index, puzzle_rules.SKILL_NAMES[index])
        name, description = labels.get(index, (default, puzzle_rules.description(index)))
        rows.append(dict(id=index, kind="skillType", name=name, description=description))
    return rows


def update_skill_type(path, identifier, name, description, expected):
    """Only edit admin metadata. Enum values and per-skill effects are independent."""
    if (type(identifier) is not int or identifier not in range(len(puzzle_rules.SKILL_NAMES))
            or not isinstance(name, str) or not name.strip() or len(name) > 100
            or not isinstance(description, str) or len(description) > 1000
            or any(ord(c) < 32 and c not in "\n\t" for c in name + description)):
        raise ValueError("invalid skill type text")
    with core.connect(path) as db, db:
        db.begin(write=True)
        if not db.fetch(tables.SkillTypes, type_index=identifier).fetchone():
            raise LookupError("unknown skill type")
        current = _type_rows(db, [identifier])[0]
        if expected != {key: current[key] for key in ("name", "description")}:
            raise ValueError("skill type changed since it was loaded")
        db.sync(tables.SkillTypeLabels(identifier, name, description))


def skill_library(path, kind=None):
    skills, effects, indexes = definition_database.read_skill_library(path)
    symbols = {}
    for enum_name, value, symbol in definition_database.read_client_symbols(path):
        symbols.setdefault(enum_name, {})[value] = symbol
    if kind is not None:
        if kind not in ("skill", "special"):
            raise ValueError("unknown ability kind")
        skills = [row for row in skills if row["kind"] == kind]
        effects = [row for row in effects if row["kind"] == kind]
        for key in (("EmSpatid", "PuzzleSpecialType") if kind == "skill" else ("PuzzleSkillType",)):
            symbols.pop(key, None)
    parsed = skill_definitions.parse(skills, effects, indexes)
    effects_by_id = {row["id"]: row for row in effects}
    references = {effect["id"]: [] for effect in effects}
    for row in skills:
        references[row["effect_id"]].append(row["id"])
    metadata = {}
    if kind != "special":
        with core.connect(path) as db:
            metadata["skill_types"] = _type_rows(db, indexes["skill"])
        metadata.update(missing_skills=_missing_skills(skills, effects, indexes),
                        skill_names=puzzle_rules.SKILL_NAMES, skill_examples=puzzle_rules.SKILL_EXAMPLES)
    if kind != "skill":
        metadata["special_rules"] = puzzle_rules.special_rules()
    return {"records": [{"id": row["id"], "kind": row["kind"], "name": row["name"],
                         "description": row["description"],
                         "param": parsed[row["id"]]["param"],
                         "revision": _skill_revision(row, effects_by_id)} for row in skills],
            "indexes": {kind: indexes[kind]} if kind else indexes, "client_symbols": symbols,
            **metadata,
            "effects": [{"id": effect["id"], "kind": effect["kind"],
                         "values": {key: str(value) for key, value in effect["param"].items()},
                         "revision": _effect_revision(effect),
                         "references": references[effect["id"]]}
                        for effect in effects]}


def update_skill_effect(path, identifier, kind, changes, expected):
    fields = definition_fields.SKILL if kind == "skill" else definition_fields.SPECIAL
    integer_fields = set(fields[:4]) if kind == "skill" else set(fields)
    if (type(identifier) is not int or not 0 <= identifier < 2 ** 31
            or kind not in ("skill", "special") or not isinstance(changes, dict) or not changes
            or not set(changes) <= set(fields) or not isinstance(expected, (str, dict))):
        raise ValueError("invalid skill effect changes")
    values = {}
    for key, value in changes.items():
        if key in integer_fields:
            if (not isinstance(value, str) or len(value) > 11
                    or not re.fullmatch(r"-?[0-9]+", value)):
                raise ValueError("invalid skill effect integer")
            number = int(value)
            if not -(2 ** 31) <= number < 2 ** 31:
                raise ValueError("skill effect integer out of range")
            values[key] = number
        else:
            values[key] = _protocol_number(value)
    with core.connect(path) as db:
        db.begin(write=True)
        with db:
            records, indexes = definition_database.read_connection(db)
            effect = next((row for row in records[3]
                           if row["id"] == identifier and row["kind"] == kind), None)
            if effect is None:
                raise LookupError("skill effect not found")
            # Studio carries the original scalar fields. Compare under the same
            # locks as the revision-based API, including untouched shared fields.
            if isinstance(expected, dict):
                matches = (set(expected) == set(fields)
                           and all(type(value) in (int, float) and effect["param"][key] == value
                                   for key, value in expected.items()))
            else:
                matches = _effect_revision(effect) == expected
            if not matches:
                raise ValueError("skill effect changed since it was loaded")
            if "em_geo" in values and values["em_geo"] - 1 not in indexes["special"]:
                raise ValueError("unknown special type")
            if (kind == "skill" and "em_cnattypeid" in values
                    and values["em_cnattypeid"] not in (0, 10000)
                    and values["em_cnattypeid"] - 1 not in indexes["skill"]):
                raise ValueError("unknown skill type")
            effect["param"].update(values)
            catalog = character_definitions.parse(*records, indexes=indexes)
            model = tables.SkillEffects if kind == "skill" else tables.SpecialEffects
            db.change(model, effect["param"], id=identifier)
            effects = {row["id"]: row for row in records[3]}
            revisions = {str(row["id"]): _skill_revision(row, effects) for row in records[2]
                         if row["effect_id"] == identifier and row["kind"] == kind}
            result = {"values": {key: str(value) for key, value in effect["param"].items()},
                      "revision": _effect_revision(effect), "skill_revisions": revisions}
            return _published_catalog(db, catalog), result


def update_skill_text(path, identifier, kind, name, description, expected):
    if (type(identifier) is not int or not 0 <= identifier < 2 ** 31
            or kind not in ("skill", "special") or not isinstance(name, str)
            or not name.strip() or len(name) > 100 or not isinstance(description, str)
            or not description.strip() or len(description) > 1000 or not isinstance(expected, dict)
            or set(expected) != {"name", "description"}
            or any(ord(char) < 32 and char not in "\n\t" for char in name + description)):
        raise ValueError("invalid skill text")
    with core.connect(path) as db:
        db.begin(write=True)
        with db:
            records, indexes = definition_database.read_connection(db)
            row = next((entry for entry in records[2]
                        if entry["id"] == identifier and entry["kind"] == kind), None)
            if row is None:
                raise LookupError("skill record not found")
            if any(row[key] != expected[key] for key in ("name", "description")):
                raise ValueError("skill record changed since it was loaded")
            if (kind == "skill" and name != row["name"] and re.search(r"LV[0-9]+$", name, re.IGNORECASE)
                    and any(other["kind"] == "skill" and other["id"] != identifier
                            and other["name"].casefold() == name.casefold() for other in records[2])):
                raise ValueError("duplicate skill level")
            row["name"], row["description"] = name, description
            catalog = character_definitions.parse(*records, indexes=indexes)
            model = tables.Skills if kind == "skill" else tables.Specials
            db.change(model, dict(name=name, description=description), id=identifier)
            return _published_catalog(db, catalog), _skill_revision(row, {item["id"]: item for item in records[3]})
