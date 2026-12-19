"""Validated management operations on the unified database."""

import copy
import decimal
import hashlib
import json
import math
import re
from pathlib import Path

import character_definitions
import character_synthesis
import database
import database.core
from database import definitions as definition_database
from database import atlas, definition_fields
from database.paths import DatabasePaths
import numeric_rules
import skill_definitions
import puzzle_rules
from .inventory import _read_character


PAGE_SIZE = 50
CHARACTER_PAGE_SIZE = 10
STAR_PAGE_SIZE = 50
_RATES = ("em_hprate", "em_atrate", "em_rerate", "em_defrate")
_STATISTICS = ("em_hpmini", "em_hpmax", "em_atmini", "em_atmax", "em_remini", "em_remax", "em_maxlv",
               *_RATES, "cost")
_AWAKE_DEFAULTS = ("hp_up", "atk_up", "rec_up", "lv", "cost")
_STATEMENTS = {}
_name = None
_lines = []
for _line in Path(__file__).with_name("admin_statements.sql").read_text(encoding="utf-8").splitlines():
    if _line.startswith("-- name: "):
        if _name is not None:
            _STATEMENTS[_name] = "\n".join(_lines).strip()
        _name, _lines = _line.removeprefix("-- name: ").strip(), []
        if not _name or _name in _STATEMENTS:
            raise ValueError("invalid admin statement")
    elif _name is None:
        if _line.strip():
            raise ValueError("admin statement file must start with a name")
    else:
        _lines.append(_line)
if _name is not None:
    _STATEMENTS[_name] = "\n".join(_lines).strip()
if not _STATEMENTS or any(not statement for statement in _STATEMENTS.values()):
    raise ValueError("empty admin statement")


def _revision(row, parameter, collection, grace_max=None):
    value = [row["name"], row["star_id"], parameter["param"]["em_attribute"],
             parameter["skill_ids"], parameter.get("special_override"),
             collection["collection_no"], grace_max]
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _grace_max(db, identifier):
    row = db.execute(_STATEMENTS["grace_capability"], (identifier,)).fetchone()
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


def _character_copy_revision(character, parameter, collection, grace):
    value = [character, parameter, collection, grace]
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                     allow_nan=False).encode("ascii")).hexdigest()


def _initial_values(character, parameter):
    return {"model_id": str(character["model_id"]),
            **{key: str(parameter["awake_param"][key]) for key in _AWAKE_DEFAULTS}}


def _initial_revision(character, parameter):
    return hashlib.sha256(json.dumps([character["model_id"], parameter["awake_param"]],
                                     sort_keys=True, allow_nan=False).encode("ascii")).hexdigest()


def list_characters(path, search, page, excluded=(), page_size=CHARACTER_PAGE_SIZE):
    if (not isinstance(search, str) or len(search) > 100
            or type(page) is not int or not 1 <= page <= 2 ** 31):
        raise ValueError("invalid search or page")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_read"])
        number = search.strip().casefold().removeprefix("no.").strip()
        filters = (search, search, search, number, json.dumps(list(excluded)))
        total = db.execute(_STATEMENTS["count_characters"], filters).fetchone()[0]
        rows = db.execute(_STATEMENTS["list_characters"],
                          (*filters, page_size, (page - 1) * page_size))
        characters = []
        for row in rows:
            param = {"em_attribute": row[4]}
            parameter = {"param": param, "skill_ids": dict(zip(
                ("em_spat", "em_cnat", "em_cnat2", "em_cnat3", "em_cnat4"), row[5:10]))}
            override = {key: value for key, value in zip(
                ("em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"), row[10:])
                if value is not None}
            if override:
                parameter["special_override"] = override
            character = {"id": row[0], "name": row[1], "star_id": row[2],
                         "star_level": definition_database.STAR_LEVELS.get(row[2], row[3]), "attribute": param["em_attribute"],
                         "collection_no": row[14]}
            character["revision"] = _revision(character, parameter, {
                "collection_no": row[14]}, _grace_max(db, row[0]))
            characters.append(character)
        return {"total": total, "page": page, "page_size": page_size, "characters": characters}


def _available_skill(raw, indexes):
    return type(raw) is int and 1 <= raw <= len(puzzle_rules.SKILL_NAMES) and raw - 1 in indexes["skill"]


def character_detail(path, character_id):
    if type(character_id) is not int or character_id < 0:
        raise ValueError("invalid character id")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_read"])
        records, indexes = definition_database.read_connection(db)
        grace_max = _grace_max(db, character_id)
    catalog = character_definitions.parse(*records, indexes=indexes)
    if character_id not in catalog:
        raise LookupError("character not found")
    row = catalog[character_id]
    parameter = next(item for item in records[1] if item["id"] == character_id)
    character = next(item for item in records[0] if item["id"] == character_id)
    collection = next(item for item in records[5] if item["id"] == character_id)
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
        "copy_revision": _character_copy_revision(character, parameter, collection, grace_max),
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


def create_character(path, item, complete_models):
    keys = {"id", "name", "model_id", "star_id", "collection_no", "attribute"}
    if (not isinstance(item, dict) or set(item) != keys or any(
            type(item[k]) is not int or not 0 <= item[k] < 2**31 for k in keys - {"name"})
            or not item["id"] or item["star_id"] not in definition_database.STAR_LEVELS
            or item["attribute"] > 4 or not isinstance(item["name"], str)
            or not item["name"].strip() or len(item["name"]) > 100 or not item["name"].isprintable()):
        raise ValueError("请检查武将编号、名称、星级和属性")
    if not complete_models or item["model_id"] not in complete_models:
        raise ValueError("武将需要完整立绘和头像")
    with database.core.connect(path) as db, db:
        db.execute(_STATEMENTS["begin_write"])
        records, indexes = definition_database.read_connection(db)
        identifier = item["id"]
        if any(r["id"] == identifier for r in records[0]):
            raise ValueError("武将 ID 已存在，包括保留定义")
        if any(r["collection_no"] == item["collection_no"] for r in records[5]):
            raise ValueError("图鉴号已存在")
        # 测试兼容初值。独立构建新定义，不继承其他武将的配招、换装或觉醒。
        row = dict(id=identifier, name=item["name"].strip(), model_id=item["model_id"],
                   star_id=item["star_id"], awake_model_id=0)
        param = dict.fromkeys(definition_fields.CHARACTER, 0)
        param.update(em_id=identifier, em_name=row["name"], model_id=row["model_id"],
                     rarity_id=row["star_id"], book_no=item["collection_no"], em_attribute=item["attribute"],
                     em_race_name="", has_description=False, cost=100, em_maxlv=100, em_cnt=3, atk_num=1,
                     em_hpmini=100, em_hpmax=100, em_hpnow=100, em_atmini=100, em_atmax=100,
                     em_remini=100, em_remax=100, em_hprate=1.0, em_atrate=1.0, em_rerate=1.0, em_defrate=1.0)
        awake = dict.fromkeys(definition_fields.AWAKE, 0)
        awake["lv_max"] = False
        skills = skill_definitions.parse(records[2], records[3], indexes)
        ordinary = next((key for key in sorted(skills) if skills[key]["kind"] == "skill"
                         and _available_skill(skills[key]["param"]["em_cnattypeid"], indexes)), None)
        special = next((key for key in sorted(skills) if skills[key]["kind"] == "special"
                        and skills[key]["param"]["em_geo"] - 1 in indexes["special"]), None)
        if ordinary is None or special is None:
            raise ValueError("缺少可用的技能或必杀")
        skill_ids = dict.fromkeys(character_definitions.SKILLS, ordinary)
        skill_ids["em_spat"] = special
        params = dict(id=identifier, param=param, awake_param=awake, skill_ids=skill_ids)
        entry = dict(id=identifier, collection_no=item["collection_no"])
        return _insert_character(db, records, indexes, row, params, entry)


def copy_character(path, identifier, source_id, collection_no, expected):
    if (any(type(value) is not int or not 0 <= value < 2 ** 31
            for value in (identifier, source_id, collection_no)) or not isinstance(expected, str)):
        raise ValueError("invalid character copy")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            records, indexes = definition_database.read_connection(db)
            source = next((row for row in records[0] if row["id"] == source_id), None)
            if source is None:
                raise LookupError("source character not found")
            parameter = next(row for row in records[1] if row["id"] == source_id)
            collection = next(row for row in records[5] if row["id"] == source_id)
            grace = _grace_max(db, source_id)
            if _character_copy_revision(source, parameter, collection, grace) != expected:
                raise ValueError("source character changed since it was loaded")
            if any(row["id"] == identifier for row in records[0]):
                raise ValueError("character identifier already exists")
            cloned = {**source, "id": identifier}
            params = copy.deepcopy(parameter)
            params["id"] = identifier
            params["param"]["em_id"] = identifier
            entry = {**collection, "id": identifier, "collection_no": collection_no}
            return _insert_character(db, records, indexes, cloned, params, entry, grace)


def _insert_character(db, records, indexes, cloned, params, entry, grace=None):
    identifier, collection_no = cloned["id"], entry["collection_no"]
    records[0].append(cloned)
    records[1].append(params)
    records[5].append(entry)
    catalog = character_definitions.parse(*records, indexes=indexes)
    db.execute(_STATEMENTS["insert_character_copy"], (
        identifier, cloned["name"], cloned["model_id"], cloned["star_id"],
        cloned["awake_model_id"], collection_no))
    db.execute(_STATEMENTS["insert_character_parameter_copy"], (
        identifier, *definition_fields.values(definition_fields.CHARACTER, params["param"]),
        *definition_fields.values(definition_fields.AWAKE, params["awake_param"]),
        *(params["skill_ids"][key] for key in
          ("em_spat", "em_cnat", "em_cnat2", "em_cnat3", "em_cnat4"))))
    if "special_override" in params:
        override = params["special_override"]
        db.execute(_STATEMENTS["update_special_override"], (
            identifier, *(override.get(key) for key in
                          ("em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"))))
    if grace is not None:
        db.execute(_STATEMENTS["update_grace_capability"], (identifier, grace))
    return catalog


def delete_character(path, identifier, expected):
    if (type(identifier) is not int or not 0 <= identifier < 2 ** 31
            or not isinstance(expected, str)):
        raise ValueError("invalid character deletion")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            records, indexes = definition_database.read_connection(db)
            source = next((row for row in records[0] if row["id"] == identifier), None)
            if source is None:
                raise LookupError("character not found")
            parameter = next(row for row in records[1] if row["id"] == identifier)
            collection = next(row for row in records[5] if row["id"] == identifier)
            grace = _grace_max(db, identifier)
            if _character_copy_revision(source, parameter, collection, grace) != expected:
                raise ValueError("character changed since it was loaded")
            if db.execute(_STATEMENTS["any_player_character_history"]).fetchone()[0]:
                raise ValueError("character deletion is unavailable while player data or draw history exists")
            state = atlas.load(path)
            if identifier in state["archived"] or any(m["template_id"] == identifier for m in state["monsters"]):
                raise ValueError("该定义仍关联资源分类或妖魔技能")
            model = source["model_id"]
            if db.execute(_STATEMENTS["character_definition_references"],
                          (identifier, identifier, identifier, model, identifier, model)).fetchone()[0]:
                raise ValueError("character is referenced by a tutorial, costume or story model")
            rules = character_synthesis.load_rules(db)
            if any(row["chara_id"] == identifier for row in rules["awakening_materials"]):
                raise ValueError("character is referenced by awakening material rules")
            records[0].remove(source)
            records[1].remove(parameter)
            records[5].remove(collection)
            catalog = character_definitions.parse(*records, indexes=indexes)
            for name in ("delete_grace_capability", "delete_character_override",
                         "delete_character_parameter", "delete_character_definition"):
                db.execute(_STATEMENTS[name], (identifier,))
            return catalog


def update_character_statistics(path, identifier, changes, expected):
    if (type(identifier) is not int or not 0 <= identifier < 2 ** 31
            or not isinstance(changes, dict) or not changes
            or not set(changes) <= set(_STATISTICS) or not isinstance(expected, str)):
        raise ValueError("invalid character statistics")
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
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            records, indexes = definition_database.read_connection(db)
            parameter = next((row for row in records[1] if row["id"] == identifier), None)
            if parameter is None:
                raise LookupError("character not found")
            if _statistics_revision(_statistics(parameter)) != expected:
                raise ValueError("character statistics changed since they were loaded")
            if "em_maxlv" in values and values["em_maxlv"] != parameter["param"]["em_maxlv"]:
                maximum = values["em_maxlv"]
                if not 1 <= maximum <= 10000:
                    raise ValueError("character level cap must be between 1 and 10000")
                progression = numeric_rules.load_character_progression(db)
                initial = character_definitions.values(db)
                if maximum < max(progression["initial_level"], initial["initial_level"]):
                    raise ValueError("character level cap is below the initial level")
                numeric_rules.character_max_level(progression, maximum, progression["breakthrough"]["max_tier"])
                numeric_rules.character_cumulative_experience_for_level(maximum + 1, progression, maximum + 1)
            param = parameter["param"]
            if "em_hpmini" in values and param["em_hpnow"] == param["em_hpmini"]:
                param["em_hpnow"] = values["em_hpmini"]
            param.update(values)
            catalog = character_definitions.parse(*records, indexes=indexes)
            db.execute(_STATEMENTS["update_character_statistics"],
                       (*(param[key] for key in _STATISTICS), param["em_hpnow"], identifier))
            result = _statistics(parameter)
            return catalog, {"values": result, "revision": _statistics_revision(result)}


def update_character_initial_values(path, identifier, changes, expected):
    if (type(identifier) is not int or not 0 <= identifier < 2 ** 31
            or not isinstance(changes, dict) or not changes
            or not set(changes) <= {"model_id", *_AWAKE_DEFAULTS} or not isinstance(expected, str)):
        raise ValueError("invalid character initial values")
    values = {}
    for key, value in changes.items():
        if not isinstance(value, str) or len(value) > 10 or not re.fullmatch(r"[0-9]+", value):
            raise ValueError("invalid character initial value")
        number = int(value)
        if number >= 2 ** 31:
            raise ValueError("character initial value out of range")
        values[key] = number
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            records, indexes = definition_database.read_connection(db)
            character = next((row for row in records[0] if row["id"] == identifier), None)
            if character is None:
                raise LookupError("character not found")
            parameter = next(row for row in records[1] if row["id"] == identifier)
            if _initial_revision(character, parameter) != expected:
                raise ValueError("character initial values changed since they were loaded")
            if "model_id" in values and values["model_id"] != character["model_id"]:
                model = values["model_id"]
                if model == 0 or not any(row["model_id"] == model for row in records[0]):
                    raise ValueError("model must be used by an existing character")
                if db.execute(_STATEMENTS["any_player_character_history"]).fetchone()[0]:
                    raise ValueError("model cannot be changed while player data or draw history exists")
                if db.execute(_STATEMENTS["orphaned_story_model"],
                              (character["model_id"], identifier, character["model_id"])).fetchone()[0]:
                    raise ValueError("model is referenced by a story character")
                character["model_id"] = model
                parameter["param"]["model_id"] = model
            if "lv" in values:
                maximum = character_synthesis.load_rules(db)["awakening_max_level"]
                if values["lv"] > maximum:
                    raise ValueError("initial awakening level exceeds the configured maximum")
                parameter["awake_param"]["lv_max"] = values["lv"] == maximum
            parameter["awake_param"].update({key: value for key, value in values.items()
                                             if key in _AWAKE_DEFAULTS})
            catalog = character_definitions.parse(*records, indexes=indexes)
            db.execute(_STATEMENTS["update_character_model"], (character["model_id"], identifier))
            awake = parameter["awake_param"]
            db.execute(_STATEMENTS["update_character_initial_values"],
                       (parameter["param"]["model_id"], *(awake[key] for key in _AWAKE_DEFAULTS),
                        int(awake["lv_max"]), identifier))
            return catalog, {"values": _initial_values(character, parameter),
                             "revision": _initial_revision(character, parameter)}


def update_characters(path, changes):
    if not isinstance(changes, list) or not 1 <= len(changes) <= 100:
        raise ValueError("provide between 1 and 100 character changes")
    seen = set()
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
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
                if "grace_max" in change:
                    maximum = change["grace_max"]
                    if maximum is not None and (type(maximum) is not int or not 0 <= maximum < 2 ** 31):
                        raise ValueError("invalid grace capability")
                    for owner, serial in db.execute(_STATEMENTS["grace_capability_conflict"], (identifier,)):
                        instance = _read_character(db, owner, identifier, serial)
                        slots = instance.get("grace_num", 0)
                        if type(slots) is not int or slots < 0:
                            raise ValueError("invalid owned instance grace count")
                        if slots > (maximum or 0):
                            raise ValueError("grace capability is below an owned instance")
                    grace_values[identifier] = maximum
                if "collection_no" in change:
                    number = change["collection_no"]
                    if type(number) is not int or not 0 <= number < 2 ** 31:
                        raise ValueError("invalid collection number")
                    collection["collection_no"] = number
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
                    row["star_id"] = star_id
                    parameter["param"]["rarity_id"] = star_id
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
            catalog = character_definitions.parse(*records, indexes=indexes)
            for change in changes:
                if "collection_no" in change:
                    db.execute(_STATEMENTS["temporary_collection_number"], (-change["id"] - 1, change["id"]))
            for change in changes:
                identifier = change["id"]
                row, parameter, collection = characters[identifier], parameters[identifier], collections[identifier]
                if "grace_max" in change:
                    maximum = grace_values[identifier]
                    if maximum is None:
                        db.execute(_STATEMENTS["delete_grace_capability"], (identifier,))
                    else:
                        db.execute(_STATEMENTS["update_grace_capability"], (identifier, maximum))
                if "special" in change:
                    override = parameter["special_override"]
                    db.execute(_STATEMENTS["update_special_override"], (
                        identifier, *(override.get(key) for key in
                                      ("em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"))))
                db.execute(_STATEMENTS["update_character_name"], (
                    row["name"], row["star_id"], collection["collection_no"], identifier))
                db.execute(_STATEMENTS["update_character_parameters"],
                           (parameter["param"]["em_name"], parameter["param"]["em_attribute"],
                            parameter["param"]["rarity_id"],
                            parameter["skill_ids"]["em_cnat"], parameter["skill_ids"]["em_cnat2"],
                            parameter["skill_ids"]["em_cnat3"], parameter["skill_ids"]["em_cnat4"],
                            identifier))
            return catalog, {identifier: _revision(characters[identifier], parameters[identifier], collections[identifier],
                                                   grace_values[identifier])
                             for identifier in seen}


def list_players(path, search, page, page_size=PAGE_SIZE):
    if (not isinstance(search, str) or len(search) > 100
            or type(page) is not int or not 1 <= page <= 2 ** 31):
        raise ValueError("invalid search or page")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_read"])
        total = db.execute(_STATEMENTS["count_players"], (search, search)).fetchone()[0]
        rows = db.execute(_STATEMENTS["list_players"], (search, search, page_size, (page - 1) * page_size))
        return {"total": total, "page": page, "page_size": page_size,
                "players": [{"user_id": row[0], "character_id": row[1]} for row in rows]}


def _user_id(user_id):
    if (not isinstance(user_id, str) or not user_id or len(user_id.encode("utf-8")) > 256
            or any(ord(char) < 32 or ord(char) == 127 for char in user_id)):
        raise ValueError("invalid player id")
    return user_id


def player_detail(path, user_id):
    from .admin_player import mail_record

    _user_id(user_id)
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_read"])
        player = db.execute(_STATEMENTS["player"], (user_id,)).fetchone()
        if player is None:
            raise LookupError("player not found")
        wallet = db.execute(_STATEMENTS["wallet"], (user_id,)).fetchone()
        items = db.execute(_STATEMENTS["player_items"], (user_id,)).fetchall()
        mails = db.execute(_STATEMENTS["player_mail"], (user_id,)).fetchall()
        draft = db.execute(_STATEMENTS["mail_draft"], (user_id,)).fetchone()
        return {
            "user_id": player[0], "character_id": player[1],
            "wallet": None if wallet is None else {"money": wallet[0], "anitama": wallet[1]},
            "items": [{"id": row[0], "name": row[1], "quantity": row[2]} for row in items],
            "mail": [{"uid": row[0], **mail_record(
                (row[1], row[7], row[2], row[8], row[3], row[4], row[5], row[6]))} for row in mails],
            "draft": None if draft is None else dict(zip(("subject", "body", "money", "anitama", "revision"), draft)),
        }


def update_player(path, user_id, changes):
    _user_id(user_id)
    if not isinstance(changes, dict) or not changes or not set(changes) <= {"wallet", "items"}:
        raise ValueError("invalid player changes")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            if db.execute(_STATEMENTS["player"], (user_id,)).fetchone() is None:
                raise LookupError("player not found")
            if "wallet" in changes:
                wallet = changes["wallet"]
                if (not isinstance(wallet, dict) or set(wallet) != {"money", "anitama", "expected"}
                        or any(type(wallet[key]) is not int or not 0 <= wallet[key] < 2 ** 31
                               for key in ("money", "anitama"))):
                    raise ValueError("invalid wallet")
                previous = db.execute(_STATEMENTS["wallet"], (user_id,)).fetchone()
                expected = wallet["expected"]
                if expected is not None and (not isinstance(expected, dict) or set(expected) != {"money", "anitama"}
                                              or any(type(value) is not int or not 0 <= value < 2 ** 31
                                                     for value in expected.values())):
                    raise ValueError("invalid expected wallet")
                if previous != (None if expected is None else (expected["money"], expected["anitama"])):
                    raise ValueError("wallet changed since it was loaded")
                db.execute(_STATEMENTS["update_wallet"], (user_id, wallet["money"], wallet["anitama"]))
            if "items" in changes:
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
                    previous = db.execute(_STATEMENTS["player_item"], (user_id, item["id"])).fetchone()
                    if previous is None:
                        raise LookupError("player item not found")
                    if previous[0] != item["expected"]:
                        raise ValueError("player item changed since it was loaded")
                    if db.execute(_STATEMENTS["update_player_item"],
                                  (item["quantity"], user_id, item["id"])).rowcount != 1:
                        raise LookupError("player item not found")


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
    statement = {"model": "resource_models", "special": "resource_specials"}[kind]
    with database.core.connect(path) as db:
        return {row[0] for row in db.execute(_STATEMENTS[statement])}


def _missing_skills(skills, effects, indexes):
    linked = {row["effect_id"] for row in skills if row["kind"] == "skill"}
    configured = {effect["param"]["em_cnattypeid"] - 1 for effect in effects
                  if effect["kind"] == "skill" and effect["id"] in linked}
    return sorted(set(indexes["skill"]).intersection(range(len(puzzle_rules.SKILL_NAMES))) - configured)


def add_skill_presets(path, expected):
    """Explicit, additive test setup. Existing effects, assignments and inventories stay intact."""
    if not isinstance(expected, list) or not expected or any(type(i) is not int for i in expected):
        raise ValueError("invalid skill preset selection")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            records, indexes = definition_database.read_connection(db)
            skills, effects = records[2:4]
            if expected != _missing_skills(skills, effects, indexes):
                raise ValueError("skill types changed since they were loaded")
            used = {row["id"] for rows in (skills, effects) for row in rows}
            identifier = 3000
            for index in expected:
                while identifier in used:
                    identifier += 1
                skill = {"id": identifier, "kind": "skill", "effect_id": identifier,
                         "name": puzzle_rules.SKILL_NAMES[index], "description": puzzle_rules.description(index)}
                effect = {"id": identifier, "kind": "skill", "param": puzzle_rules.skill_preset(index)}
                skills.append(skill)
                effects.append(effect)
                definition_database.insert_skill_with_effect(db, skill, effect)
                identifier += 1
            return character_definitions.parse(*records, indexes=indexes)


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
    labels = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='skill_type_labels'").fetchone():
        labels = {i: (name, description) for i, name, description in db.execute(
            "SELECT type_index, name, description FROM skill_type_labels")}
    rows = []
    for index in indexes:
        default = _TYPE_LABELS.get(index, puzzle_rules.SKILL_NAMES[index])
        name, description = labels.get(index, (default, puzzle_rules.description(index)))
        rows.append(dict(id=index, kind="skillType", name=name, description=description))
    return rows


def _type_database(path):
    target = path.definitions if isinstance(path, DatabasePaths) else Path(path)
    return target.resolve(strict=True).as_uri()


def update_skill_type(path, identifier, name, description, expected):
    """Only edit admin metadata. Enum values and per-skill effects are independent."""
    if (type(identifier) is not int or identifier not in range(len(puzzle_rules.SKILL_NAMES))
            or not isinstance(name, str) or not name.strip() or len(name) > 100
            or not isinstance(description, str) or len(description) > 1000
            or any(ord(c) < 32 and c not in "\n\t" for c in name + description)):
        raise ValueError("invalid skill type text")
    with database.core.connect(_type_database(path) + "?mode=rw") as db, db:
        db.execute(_STATEMENTS["begin_write"])
        if not db.execute("SELECT 1 FROM skill_types WHERE type_index=?", (identifier,)).fetchone():
            raise LookupError("unknown skill type")
        current = _type_rows(db, [identifier])[0]
        if expected != {key: current[key] for key in ("name", "description")}:
            raise ValueError("skill type changed since it was loaded")
        db.execute("""CREATE TABLE IF NOT EXISTS skill_type_labels (
            type_index INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL)""")
        db.execute("""INSERT INTO skill_type_labels VALUES (?, ?, ?)
                      ON CONFLICT(type_index) DO UPDATE SET name=excluded.name, description=excluded.description""",
                   (identifier, name, description))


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
        with database.core.connect(_type_database(path) + "?mode=ro") as db:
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
            or not set(changes) <= set(fields) or not isinstance(expected, str)):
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
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            records, indexes = definition_database.read_connection(db)
            effect = next((row for row in records[3]
                           if row["id"] == identifier and row["kind"] == kind), None)
            if effect is None:
                raise LookupError("skill effect not found")
            if _effect_revision(effect) != expected:
                raise ValueError("skill effect changed since it was loaded")
            if "em_geo" in values and values["em_geo"] - 1 not in indexes["special"]:
                raise ValueError("unknown special type")
            if (kind == "skill" and "em_cnattypeid" in values
                    and values["em_cnattypeid"] not in (0, 10000)
                    and values["em_cnattypeid"] - 1 not in indexes["skill"]):
                raise ValueError("unknown skill type")
            effect["param"].update(values)
            catalog = character_definitions.parse(*records, indexes=indexes)
            db.execute(_STATEMENTS["update_" + kind + "_effect"],
                       (*(effect["param"][key] for key in fields), identifier))
            effects = {row["id"]: row for row in records[3]}
            revisions = {str(row["id"]): _skill_revision(row, effects) for row in records[2]
                         if row["effect_id"] == identifier and row["kind"] == kind}
            return catalog, {"values": {key: str(value) for key, value in effect["param"].items()},
                             "revision": _effect_revision(effect), "skill_revisions": revisions}


def copy_skill(path, identifier, kind, source_id, expected, *, level=None):
    if level is not None:
        if type(level) is not int or not 1 <= level < 2 ** 31 or kind != "skill" or identifier is not None:
            raise ValueError("invalid skill level")
    elif type(identifier) is not int or not 0 <= identifier < 2 ** 31:
        raise ValueError("invalid skill identifier")
    if (type(source_id) is not int or not 0 <= source_id < 2 ** 31
            or kind not in ("skill", "special") or not isinstance(expected, str)):
        raise ValueError("invalid skill copy")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            records, indexes = definition_database.read_connection(db)
            source = next((row for row in records[2] if row["id"] == source_id and row["kind"] == kind), None)
            if source is None:
                raise LookupError("source skill not found")
            effects = {row["id"]: row for row in records[3]}
            if _skill_revision(source, effects) != expected:
                raise ValueError("source skill changed since it was loaded")
            if level is not None:
                base = re.sub(r"\s*LV\s*[0-9]+$", "", source["name"], flags=re.IGNORECASE).strip()
                name = f"{base}LV{level}"
                if not base or len(name) > 100 or any(
                        row["kind"] == "skill" and row["name"].casefold() == name.casefold() for row in records[2]):
                    raise ValueError("invalid or duplicate skill level")
                identifier = max(row["id"] for group in records[2:4] for row in group) + 1
                source = {**source, "name": name}
            if any(row["id"] == identifier for row in records[2]):
                raise ValueError("skill identifier already exists")
            effect = effects[source["effect_id"]]
            allowed = (_available_skill(effect["param"]["em_cnattypeid"], indexes) if kind == "skill"
                       else effect["param"]["em_geo"] - 1 in indexes["special"])
            if not allowed:
                raise ValueError("copy is unavailable for unverified skill types")
            if identifier in effects:
                raise ValueError("skill effect identifier already exists")
            copied = {**source, "id": identifier, "effect_id": identifier}
            effect = {**effect, "id": identifier, "param": dict(effect["param"])}
            records[3].append(effect)
            records[2].append(copied)
            catalog = character_definitions.parse(*records, indexes=indexes)
            definition_database.insert_skill_with_effect(db, copied, effect)
            return catalog if level is None else (catalog, identifier)


def delete_skill(path, identifier, kind, expected):
    if (type(identifier) is not int or not 0 <= identifier < 2 ** 31
            or kind not in ("skill", "special") or not isinstance(expected, str)):
        raise ValueError("invalid skill deletion")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            records, indexes = definition_database.read_connection(db)
            row = next((item for item in records[2] if item["id"] == identifier and item["kind"] == kind), None)
            if row is None:
                raise LookupError("skill not found")
            if _skill_revision(row, {item["id"]: item for item in records[3]}) != expected:
                raise ValueError("skill changed since it was loaded")
            if db.execute(_STATEMENTS["skill_references"], (identifier,) * 6).fetchone()[0]:
                raise ValueError("skill is referenced by a character")
            if db.execute(_STATEMENTS["any_player_character_history"]).fetchone()[0]:
                raise ValueError("skill deletion is unavailable while player data or draw history exists")
            records[2].remove(row)
            records[3][:] = [effect for effect in records[3] if effect["id"] != identifier]
            catalog = character_definitions.parse(*records, indexes=indexes)
            db.execute(_STATEMENTS["delete_skill" if kind == "skill" else "delete_special"], (identifier,))
            db.execute(_STATEMENTS[f"delete_{kind}_effect"], (identifier,))
            return catalog


def update_skill_text(path, identifier, kind, name, description, expected):
    if (type(identifier) is not int or not 0 <= identifier < 2 ** 31
            or kind not in ("skill", "special") or not isinstance(name, str)
            or not name.strip() or len(name) > 100 or not isinstance(description, str)
            or not description.strip() or len(description) > 1000 or not isinstance(expected, dict)
            or set(expected) != {"name", "description"}
            or any(ord(char) < 32 and char not in "\n\t" for char in name + description)):
        raise ValueError("invalid skill text")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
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
            db.execute(_STATEMENTS["update_skill_text" if kind == "skill" else "update_special_text"],
                       (name, description, identifier))
            return catalog, _skill_revision(row, {item["id"]: item for item in records[3]})


def mail_draft(path, user_id):
    _user_id(user_id)
    with database.core.connect(path) as db:
        if db.execute(_STATEMENTS["player"], (user_id,)).fetchone() is None:
            raise LookupError("player not found")
        row = db.execute(_STATEMENTS["mail_draft"], (user_id,)).fetchone()
        return None if row is None else dict(zip(("subject", "body", "money", "anitama", "revision"), row))


def update_mail_draft(path, user_id, draft, expected):
    _user_id(user_id)
    if (not isinstance(draft, dict) or set(draft) != {"subject", "body", "money", "anitama"}
            or not isinstance(draft["subject"], str) or len(draft["subject"]) > 100
            or not isinstance(draft["body"], str) or len(draft["body"]) > 4000
            or any(type(draft[key]) is not int or not 0 <= draft[key] < 2 ** 31 for key in ("money", "anitama"))
            or (expected is not None and (type(expected) is not int or not 1 <= expected < 2 ** 31))):
        raise ValueError("invalid mail draft")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            if db.execute(_STATEMENTS["player"], (user_id,)).fetchone() is None:
                raise LookupError("player not found")
            current = db.execute(_STATEMENTS["mail_draft"], (user_id,)).fetchone()
            if (None if current is None else current[4]) != expected:
                raise ValueError("mail draft changed since it was loaded")
            revision = 1 if current is None else current[4] + 1
            if revision >= 2 ** 31:
                raise ValueError("mail draft revision limit exceeded")
            db.execute(_STATEMENTS["update_mail_draft"], (user_id, draft["subject"], draft["body"],
                                                        draft["money"], draft["anitama"], revision))
            return revision
