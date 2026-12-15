"""Explicit character, skill, effect, rarity and collection definitions."""

import copy
import json
import logging
import math
import time
from pathlib import Path

import skill_definitions


DEFAULT_CATALOG = Path(__file__).with_name("character_catalog")
DEFAULT_TEMPLATE = Path(__file__).with_name("character_template.json")
CATALOG_FILES = ("characters.json", "character_parameters.json", "skills.json",
                 "skill_effects.json", "stars.json", "collections.json")
LIBRARY_FILES = ("skills.json", "skill_effects.json", "stars.json")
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
    keys = {"initial_level", "initial_experience"}
    if (not isinstance(data, dict) or set(data) != keys
            or any(not _integer(data[key]) for key in keys) or data["initial_level"] == 0):
        raise ValueError("invalid provisional character values")
    return data


def _integer(value):
    return type(value) is int and 0 <= value < 2 ** 31


def _signed_integer(value):
    return type(value) is int and -(2 ** 31) <= value < 2 ** 31


def _parameters(source):
    required = PARAM_IDENTIFIERS | PARAM_STRINGS | {"has_description", "em_spat", *SKILLS}
    numeric = PARAM_INTS | PARAM_LONGS | PARAM_DOUBLES
    if (not isinstance(source, dict) or set(source) != required | numeric
            or any(not _signed_integer(source[key]) for key in PARAM_IDENTIFIERS)
            or source["em_maxlv"] < 1
            or any(not isinstance(source[key], str) for key in PARAM_STRINGS)
            or not source["em_name"].strip() or type(source["has_description"]) is not bool):
        raise ValueError("incomplete character identity")
    param = dict(source)
    for key in PARAM_INTS | PARAM_LONGS:
        limit = 2 ** 63 if key in PARAM_LONGS else 2 ** 31
        if type(param[key]) is not int or not -limit <= param[key] < limit:
            raise ValueError("invalid provisional character attribute")
    for key in PARAM_DOUBLES:
        if (type(param[key]) not in (int, float) or not -1e308 <= param[key] <= 1e308
                or not math.isfinite(param[key])):
            raise ValueError("invalid provisional character attribute")
        param[key] = float(param[key])
    # Skills were validated in the shared library; isolate each character's copy.
    param["em_spat"] = dict(param["em_spat"])
    for key in SKILLS:
        param[key] = dict(param[key])
    return param


def _index(rows, key, kind):
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{kind} definitions must be a nonempty list")
    result = {}
    for row in rows:
        if (not isinstance(row, dict) or not _integer(row.get(key)) or row[key] in result):
            raise ValueError(f"invalid {kind} definition")
        result[row[key]] = row
    return result


def parse(rows, parameters, skills, effects, stars, collections):
    skills = skill_definitions.parse(skills, effects)
    characters = _index(rows, "id", "character")
    parameters = _index(parameters, "id", "character parameters")
    stars = _index(stars, "rarity_id", "rarity")
    collections = _index(collections, "id", "collection")
    if set(characters) != set(parameters) or set(characters) != set(collections):
        raise ValueError("incomplete character definition associations")
    catalog, numbers = {}, set()
    for row in characters.values():
        if (set(row) != {"id", "name", "model_id", "rarity", "awake_model_id"}
                or any(not _integer(row[key]) for key in ("id", "model_id", "rarity", "awake_model_id"))
                or not isinstance(row["name"], str) or not row["name"].strip()
                or row["rarity"] not in stars):
            raise ValueError("invalid character definition")
        rarity = stars[row["rarity"]]
        if (set(rarity) != {"rarity_id", "star_level"} or not _integer(rarity["star_level"])
                or rarity["star_level"] == 0):
            raise ValueError("invalid character rarity")
        character_parameters = parameters[row["id"]]
        if (set(character_parameters) != {"id", "param", "skill_ids", "awake_param"}
                or not isinstance(character_parameters["param"], dict)
                or not isinstance(character_parameters["skill_ids"], dict)
                or set(character_parameters["skill_ids"]) != {"em_spat", *SKILLS}):
            raise ValueError("invalid character parameter definition")
        param = dict(character_parameters["param"])
        if set(param) & {"em_spat", *SKILLS}:
            raise ValueError("skill definitions must be separate")
        for field, skill_id in character_parameters["skill_ids"].items():
            if not _integer(skill_id) or skill_id not in skills:
                raise ValueError(f"character skill association unavailable: character_id={row['id']} "
                                 f"field={field} skill_id={skill_id!r}")
            skill = skills[skill_id]
            kind = "special" if field == "em_spat" else "skill"
            if skill["kind"] != kind:
                raise ValueError(f"character skill kind mismatch: character_id={row['id']} "
                                 f"field={field} skill_id={skill_id}")
            param[field] = skill["param"]
        param = _parameters(param)
        if (param["em_id"] != row["id"] or param["model_id"] != row["model_id"]
                or param["rarity_id"] != row["rarity"] or param["em_name"] != row["name"]):
            raise ValueError("conflicting character definition")
        collection = collections[row["id"]]
        if (set(collection) != {"id", "collection_no"} or not _integer(collection["collection_no"])
                or collection["collection_no"] in numbers):
            raise ValueError("invalid collection number")
        awake = character_parameters["awake_param"]
        awake_fields = {"hp_up", "atk_up", "rec_up", "sp_up", "lv", "cost", "sell", "awake_model_id"}
        if (not isinstance(awake, dict) or set(awake) != awake_fields | {"lv_max"}
                or any(not _integer(awake[field]) for field in awake_fields)
                or type(awake["lv_max"]) is not bool or awake["awake_model_id"] != row["awake_model_id"]):
            raise ValueError("invalid awake parameters")
        catalog[row["id"]] = {**row, "param": param,
                              "collection_no": collection["collection_no"],
                              "awake_param": dict(awake),
                              "star_level": rarity["star_level"]}
        numbers.add(collection["collection_no"])
    return catalog


def _read_json(path, timings):
    if timings is None:
        return json.loads(path.read_text(encoding="utf-8"))
    started = time.perf_counter()
    text = path.read_text(encoding="utf-8")
    read_finished = time.perf_counter()
    value = json.loads(text)
    timings["file_read"] += read_finished - started
    timings["json_decode"] += time.perf_counter() - read_finished
    timings["files"] += 1
    return value


def read_records(path, *, timings=None):
    directory = Path(path)
    if directory.joinpath("characters.json").exists():
        if directory.joinpath("characters").exists():
            raise ValueError("ambiguous character catalog formats")
        return tuple(_read_json(directory.joinpath(name), timings) for name in CATALOG_FILES)
    libraries = [_read_json(directory.joinpath(name), timings) for name in LIBRARY_FILES]
    skill_definitions.parse(*libraries[:2])
    rows, parameters, collections = [], [], []
    for path in sorted(directory.joinpath("characters").glob("*.json")):
        if (not path.stem.isascii() or not path.stem.isdecimal()
                or not _integer(int(path.stem)) or path.stem != str(int(path.stem))):
            raise ValueError(f"invalid character definition filename: {path.name}")
        record = _read_json(path, timings)
        if (not isinstance(record, dict) or set(record) != {"character", "parameters", "collection"}
                or any(not isinstance(record[key], dict)
                       or type(record[key].get("id")) is not int
                       or record[key]["id"] != int(path.stem) for key in record)):
            raise ValueError(f"conflicting character definition file: {path.name}")
        rows.append(record["character"])
        parameters.append(record["parameters"])
        collections.append(record["collection"])
    model_path = directory / "model_ids.json"
    if model_path.exists():
        models = _read_json(model_path, timings)
        if (not isinstance(models, list) or not models or any(not _integer(model) for model in models)
                or len(models) != len(set(models)) or len(rows) != len(models)
                or {row["id"] for row in rows} != set(models)
                or any(row.get("model_id") != row["id"] for row in rows)):
            raise ValueError("resource model coverage does not match character definitions")
    return rows, parameters, *libraries[:2], libraries[2], collections


def load(path):
    if not path:
        return None
    timings = {"file_read": 0.0, "json_decode": 0.0, "files": 0}
    started = time.perf_counter()
    records = read_records(path, timings=timings)
    read_finished = time.perf_counter()
    catalog = parse(*records)
    placeholders = {
        row["id"] for row in records[2]
        if (row["kind"], row["name"], row["description"]) in {
            ("special", "Default special", "Default special attack."),
            ("skill", "Default skill", "Default skill."),
        }
    }
    affected = sum(
        any(skill_id in placeholders for skill_id in row["skill_ids"].values())
        for row in records[1]
    )
    if affected:
        logging.warning("Character catalog contains known provisional skill placeholders: "
                        "characters=%d; these are not original skills or mappings. "
                        "Other entries are not verified by this check.", affected)
    logging.info("启动耗时 phase=character_catalog_detail files=%d file_read_seconds=%.3f "
                 "json_decode_seconds=%.3f read_records_seconds=%.3f validation_seconds=%.3f",
                 timings["files"], timings["file_read"], timings["json_decode"],
                 read_finished - started, time.perf_counter() - read_finished)
    return catalog


def provisional_records(identities):
    """Copy local defaults for supplied identities, never enumerate asset or selection IDs.

    Names/models/rarity IDs are caller input. Stars, book order, awakening, stats
    and skill associations are local defaults, not recovered original mappings.
    The returned six documents can be persisted and edited independently.
    """
    characters = _index(identities, "id", "character")
    for row in characters.values():
        if (set(row) != {"id", "name", "model_id", "rarity"}
                or not isinstance(row["name"], str) or not row["name"].strip()
                or any(not _integer(row[key]) for key in ("model_id", "rarity"))):
            raise ValueError("invalid provisional character identity")
    libraries = [json.loads(DEFAULT_CATALOG.joinpath(name).read_text(encoding="utf-8"))
                 for name in LIBRARY_FILES[:2]]
    skill_definitions.parse(*libraries)
    template = json.loads(DEFAULT_TEMPLATE.read_text(encoding="utf-8"))
    if (not isinstance(template, dict) or set(template) != {"param", "skill_ids", "awake_param"}
            or any(not isinstance(value, dict) for value in template.values())):
        raise ValueError("invalid character template")
    rows, parameters, stars, collections = [], [], {}, []
    for number, row in enumerate(characters.values(), 1):
        rows.append({**copy.deepcopy(row), "awake_model_id": 0})
        param = copy.deepcopy(template)
        param["id"] = row["id"]
        param["param"].update({"em_id": row["id"], "em_name": row["name"],
                              "model_id": row["model_id"], "rarity_id": row["rarity"],
                              "book_no": number})
        parameters.append(param)
        stars[row["rarity"]] = {"rarity_id": row["rarity"], "star_level": 1}
        collections.append({"id": row["id"], "collection_no": number})
    result = rows, parameters, *libraries, list(stars.values()), collections
    parse(*result)
    return result


def stock_character(catalog, character_id, serial_no=0):
    if catalog is None or character_id not in catalog or "param" not in catalog[character_id]:
        raise LookupError(f"complete character definition unavailable: character_id={character_id}")
    if not _integer(serial_no):
        raise ValueError("invalid character serial number")
    param = copy.deepcopy(catalog[character_id]["param"])
    defaults = values()
    return {
        "auto_sell_awake_ret": False, "char_id": character_id, "serial_no": serial_no,
        "lv": defaults["initial_level"], "exp": defaults["initial_experience"], "param": param,
        "awake_param": copy.deepcopy(catalog[character_id]["awake_param"]),
        "entry_date": 0, "new_flag": True, "favorites": 0, "awake": 0,
        "grace": [], "skill": [], "grace_num": 0,
        "costume_change_id": param["costume_change_id"], "is_first": True,
        "isGraceSynthesis": False, "uid": serial_no,
    }
