"""Semantic access to character, skill and star definitions."""

import math
import os
import sqlite3
import tempfile
import threading
from contextlib import closing
from pathlib import Path

from database.paths import DatabasePaths
from database import definition_fields as fields


DEFAULT_PATH = Path(__file__).with_name("definition_bootstrap_v7.sqlite")
APPLICATION_ID = 1348092994
SCHEMA_VERSION = 7

# 测试兼容映射。v7 的一星 ID 为 0，二星和三星仅在读取时补齐。
STAR_LEVELS = {0: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7}


def _statements():
    statements, name, lines = {}, None, []
    for line in Path(__file__).with_name("definition_statements.sql").read_text(encoding="utf-8").splitlines():
        if line.startswith("-- name: "):
            if name is not None:
                statements[name] = "\n".join(lines).strip()
            name, lines = line.removeprefix("-- name: ").strip(), []
            if not name or name in statements:
                raise ValueError("invalid definition statement name")
        elif name is None:
            if line.strip():
                raise ValueError("definition statements must start with a name")
        else:
            lines.append(line)
    if name is not None:
        statements[name] = "\n".join(lines).strip()
    if not statements or any(not value for value in statements.values()):
        raise ValueError("empty definition statement")
    return statements


_SQL = _statements()
_INITIALIZE_LOCK = threading.Lock()
_RULE_TABLES = frozenset(("commander_progression_rules", "character_progression_rules",
                          "character_synthesis_rules", "character_initial_values", "recovery_rules",
                          "economy_rules", "boss_combat_rules", "home_menu_rules"))
_REQUIRED_TABLES = _RULE_TABLES | frozenset((
    "characters", "character_parameters", "skills", "skill_effects", "specials", "special_effects",
    "stars", "skill_types", "special_types", "character_special_overrides",
    "character_grace_capabilities", "story_characters", "tutorial_selections", "tutorial_stories",
    "story_gift_definitions", "gacha_config", "client_symbols"))


def _uri(path, mode):
    if isinstance(path, DatabasePaths):
        path = path.definitions
    return Path(path).resolve(strict=True).as_uri() + "?mode=" + mode


def _connect_readonly(path):
    return sqlite3.connect(_uri(path, "ro"), uri=True)


def _validated_version(db, path, target=None):
    if db.execute(_SQL["application_id"]).fetchone()[0] != APPLICATION_ID:
        raise ValueError(f"unrecognized definition database: {path}")
    version = db.execute(_SQL["schema_version"]).fetchone()[0]
    if db.execute(_SQL["integrity_check"]).fetchall() != [("ok",)]:
        raise ValueError(f"invalid definition database: {path}")
    required = _REQUIRED_TABLES if target is None or version == target else {"characters", "skills", "specials"}
    if not required <= {row[0] for row in db.execute(_SQL["table_names"])}:
        raise ValueError(f"incomplete definition database: {path}")
    return version


def _install_template(source, path):
    fd, temporary = tempfile.mkstemp(prefix=".game-init-", suffix=".sqlite", dir=path.parent)
    os.close(fd)
    try:
        with closing(sqlite3.connect(temporary)) as destination:
            source.backup(destination)
        os.link(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _backup_definitions(db, path, version):
    fd, backup = tempfile.mkstemp(prefix=f"{path.name}.v{version}.", suffix=".bak", dir=path.parent)
    os.close(fd)
    with closing(sqlite3.connect(backup)) as destination:
        db.backup(destination)


def initialize(path, template=DEFAULT_PATH):
    if isinstance(path, DatabasePaths):
        path = path.definitions
    path = Path(path)
    with _INITIALIZE_LOCK, closing(_connect_readonly(template)) as source:
        source.execute(_SQL["begin_read"])
        target = _validated_version(source, template)
        if template == DEFAULT_PATH and target != SCHEMA_VERSION:
            raise ValueError(f"unrecognized definition database: {template}")
        if not path.exists():
            _install_template(source, path)
            return
        with closing(_connect_readonly(path)) as current:
            version = _validated_version(current, path, target)
            if version == target:
                return
            _backup_definitions(current, path, version)
        # SQLite 在单个写事务中替换整库，失败时保留原定义。
        with closing(sqlite3.connect(_uri(path, "rw"), uri=True)) as destination:
            source.backup(destination)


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
    with closing(_connect_readonly(path)) as db:
        return db.execute(_SQL["select_client_symbols"]).fetchall()


def read_skill_library(path):
    with closing(_connect_readonly(path)) as db:
        db.execute(_SQL["begin_read"])
        return _read_libraries(db)


def read_connection(db):
    rows = db.execute(_SQL["select_characters"]).fetchall()
    characters = [dict(zip(("id", "name", "model_id", "star_id", "awake_model_id"), row[:5]))
                  for row in rows]
    collections = [{"id": row[0], "collection_no": row[5]} for row in rows]
    parameters = []
    for row in db.execute(_SQL["select_parameters"]):
        param_end = 1 + len(fields.CHARACTER)
        awake_end = param_end + len(fields.AWAKE)
        param = dict(zip(fields.CHARACTER, row[1:param_end]))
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
    for row in db.execute(_SQL["select_character_special_overrides"]):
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
    return (characters, parameters, skills, effects, stars, collections), indexes


def read(path):
    with closing(_connect_readonly(path)) as db:
        db.execute(_SQL["begin_read"])
        return read_connection(db)


def has_model(path, model_id):
    with closing(_connect_readonly(path)) as db:
        return db.execute(_SQL["has_model"], (model_id,)).fetchone() is not None


def read_story_characters(path):
    with closing(_connect_readonly(path)) as db:
        return [dict(zip(("id", "name", "model_id", "star_id"), row))
                for row in db.execute(_SQL["select_story_characters"])]


def save_story_character(path, row):
    if (not isinstance(row, dict) or set(row) != {"id", "name", "model_id", "star_id"}
            or type(row["id"]) is not int or row["id"] != 32000
            or not isinstance(row["name"], str) or not row["name"].strip()
            or type(row["model_id"]) is not int
            or type(row["star_id"]) is not int or not 0 <= row["star_id"] < 2 ** 31):
        raise ValueError("invalid story character definition")
    with closing(sqlite3.connect(_uri(path, "rw"), uri=True)) as db:
        db.execute(_SQL["begin_write"])
        with db:
            if db.execute(_SQL["has_model"], (row["model_id"],)).fetchone() is None:
                raise ValueError("invalid story character definition")
            db.execute(_SQL["upsert_story_character"],
                       (row["id"], row["name"], row["model_id"], row["star_id"]))


def read_tutorials(path):
    with closing(_connect_readonly(path)) as db:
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
    with closing(sqlite3.connect(_uri(path, "rw"), uri=True)) as db:
        db.execute(_SQL["begin_write"])
        with db:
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
    with closing(_connect_readonly(path)) as db:
        return [dict(zip(_STORY_GIFT_FIELDS, row)) for row in db.execute(_SQL["select_story_gift_definitions"])]


def save_story_gifts(path, rows):
    with closing(sqlite3.connect(_uri(path, "rw"), uri=True)) as db:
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
    if isinstance(path, sqlite3.Connection):
        return _decode_rule_rows(path.execute(_SQL["select_" + domain]))
    with closing(_connect_readonly(path)) as db:
        return _decode_rule_rows(db.execute(_SQL["select_" + domain]))


def write_rules(db, domain, value):
    """Replace one rule set inside the caller's definition transaction."""
    if domain not in _RULE_TABLES:
        raise ValueError("unknown rule domain")
    rows = list(_rule_rows(value))
    db.execute(_SQL["clear_" + domain])
    db.executemany(_SQL["insert_" + domain], rows)


def save_rules(path, domain, value):
    with closing(sqlite3.connect(_uri(path, "rw"), uri=True)) as db:
        db.execute(_SQL["begin_write"])
        with db:
            write_rules(db, domain, value)


def read_indexes(path=DEFAULT_PATH):
    with closing(_connect_readonly(path)) as db:
        return {kind: [row[0] for row in db.execute(_SQL["select_local_" + kind + "_types"])]
                for kind in ("skill", "special")}


def assign_specials(path, assignments):
    with closing(sqlite3.connect(_uri(path, "rw"), uri=True)) as db:
        with db:
            for character_id, special_id in assignments:
                if (type(character_id) is not int or type(special_id) is not int
                        or db.execute(_SQL["has_special"], (special_id,)).fetchone() is None):
                    raise ValueError("invalid special assignment")
                if db.execute(_SQL["update_character_special"],
                              (special_id, character_id)).rowcount != 1:
                    raise ValueError(f"unknown character_id={character_id}")


def assign_local_special_types(path):
    """Replace only the old type-100 assignment; never modify explicit type overrides."""
    import puzzle_rules
    import character_definitions

    with closing(sqlite3.connect(_uri(path, "rw"), uri=True)) as db:
        db.execute(_SQL["begin_write"])
        with db:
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


def assign_local_ordinary_skills(path):
    """Fill the legacy empty slots with the two verified parameter-independent types."""
    import character_definitions

    with closing(sqlite3.connect(_uri(path, "rw"), uri=True)) as db:
        db.execute(_SQL["begin_write"])
        with db:
            records, indexes = read_connection(db)
            catalog = character_definitions.parse(*records, indexes=indexes)
            available = {}
            for record in records[2]:
                if record["kind"] == "skill":
                    effect = next(item for item in records[3] if item["id"] == record["effect_id"])
                    if effect["param"]["em_cnattypeid"] in (56, 57):
                        available[effect["param"]["em_cnattypeid"]] = record["id"]
            if set(available) != {56, 57}:
                raise ValueError("the two local protection skill records are required")
            changes = []
            for parameter in records[1]:
                changed = False
                for position, field in enumerate(("em_cnat", "em_cnat2", "em_cnat3", "em_cnat4")):
                    old = catalog[parameter["id"]]["param"][field]
                    if old["em_cnattypeid"] == 0 and old["em_cnatname"] == "Default skill":
                        parameter["skill_ids"][field] = available[56 + (parameter["id"] + position) % 2]
                        changed = True
                if changed:
                    changes.append((*(parameter["skill_ids"][key] for key in
                                      ("em_cnat", "em_cnat2", "em_cnat3", "em_cnat4")), parameter["id"]))
            character_definitions.parse(*records, indexes=indexes)
            db.executemany(_SQL["update_local_ordinary_slots"], changes)
            return len(changes)


def create(path, records, indexes):
    path = Path(path)
    characters, parameters, skills, effects, stars, collections = records
    collection = {row["id"]: row for row in collections}
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(path)) as db:
        with db:
            db.execute(_SQL["begin_read"])
            db.execute(_SQL["set_application_id"])
            db.execute(_SQL["set_schema_version"])
            for name in ("client_symbols", "characters", "character_parameters", "skills", "skill_effects",
                         "specials", "special_effects", "stars", "skill_types", "special_types",
                         "character_special_overrides", "character_grace_capabilities", "story_characters",
                         "tutorial_selections", "tutorial_stories", "story_gift_definitions", "gacha_config",
                         *_RULE_TABLES):
                db.execute(_SQL["create_" + name])
            db.executemany(_SQL["insert_client_symbol"], read_client_symbols(DEFAULT_PATH))
            db.execute(_SQL["initialize_gacha_config_default"])
            db.executemany(_SQL["insert_character"], (
                (r["id"], r["name"], r["model_id"], r["star_id"], r["awake_model_id"],
                 collection[r["id"]]["collection_no"])
                for r in characters))
            db.executemany(_SQL["insert_parameter"], (
                (r["id"], *fields.values(fields.CHARACTER, r["param"]),
                 *fields.values(fields.AWAKE, r["awake_param"]),
                 *(r["skill_ids"][key] for key in ("em_spat", "em_cnat", "em_cnat2",
                                                    "em_cnat3", "em_cnat4"))) for r in parameters))
            db.executemany(_SQL["insert_character_special_override"], (
                (r["id"], *(r["special_override"].get(key) for key in
                            ("em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid")))
                for r in parameters if "special_override" in r))
            for kind in ("skill", "special"):
                db.executemany(_SQL["insert_" + kind], (
                    (r["id"], r["name"], r["description"], r["effect_id"])
                    for r in skills if r["kind"] == kind))
                db.executemany(_SQL["insert_" + kind + "_effect"], (
                    (r["id"], *fields.values(
                        fields.SKILL if kind == "skill" else fields.SPECIAL, r["param"]))
                    for r in effects if r["kind"] == kind))
                db.executemany(_SQL["insert_" + kind + "_type"], ((i,) for i in indexes[kind]))
            db.executemany(_SQL["insert_star"], ((r["star_id"], r["star_level"]) for r in stars))
