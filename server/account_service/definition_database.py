"""Semantic access to character, skill and star definitions."""

import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path


DEFAULT_PATH = Path(__file__).with_name("definition_bootstrap_v3.sqlite")
APPLICATION_ID = 1348092994
SCHEMA_VERSION = 3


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


def _uri(path, mode):
    return Path(path).resolve(strict=True).as_uri() + "?mode=" + mode


def _connect_readonly(path):
    return sqlite3.connect(_uri(path, "ro"), uri=True)


def _validate_database(path):
    with closing(_connect_readonly(path)) as db:
        if (db.execute(_SQL["application_id"]).fetchone()[0] != APPLICATION_ID
                or db.execute(_SQL["schema_version"]).fetchone()[0] != SCHEMA_VERSION):
            raise ValueError(f"unrecognized definition database: {path}")
        if db.execute(_SQL["integrity_check"]).fetchall() != [("ok",)]:
            raise ValueError(f"invalid definition database: {path}")


def initialize(path, template=DEFAULT_PATH):
    path = Path(path)
    if path.exists():
        _validate_database(path)
        return
    fd, temporary = tempfile.mkstemp(prefix=".game-init-", suffix=".sqlite", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as destination, Path(template).open("rb") as source:
            shutil.copyfileobj(source, destination)
            destination.flush()
            os.fsync(destination.fileno())
        _validate_database(temporary)
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass
        _validate_database(path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _read_libraries(db):
    skills, effects = [], []
    for kind in ("skill", "special"):
        entries = db.execute(_SQL["select_" + ("skills" if kind == "skill" else "specials")])
        skills.extend({"id": row[0], "kind": kind, "name": row[1], "description": row[2],
                       "effect_id": row[3]} for row in entries)
        effects.extend({"id": row[0], "kind": kind, "param": json.loads(row[1])}
                       for row in db.execute(_SQL["select_" + kind + "_effects"]))
    indexes = {kind: [row[0] for row in db.execute(_SQL["select_" + kind + "_types"])]
               for kind in ("skill", "special")}
    return skills, effects, indexes


def read_skill_library(path):
    with closing(_connect_readonly(path)) as db:
        db.execute(_SQL["begin_read"])
        return _read_libraries(db)


def read_connection(db):
    rows = db.execute(_SQL["select_characters"]).fetchall()
    characters = [dict(zip(("id", "name", "model_id", "rarity", "awake_model_id"), row[:5]))
                  for row in rows]
    collections = [{"id": row[0], "collection_no": row[5], "visible": bool(row[6])} for row in rows]
    parameters = []
    for row in db.execute(_SQL["select_parameters"]):
        parameters.append({"id": row[0], "param": json.loads(row[1]),
                           "awake_param": json.loads(row[2]),
                           "skill_ids": dict(zip(("em_spat", "em_cnat", "em_cnat2",
                                                  "em_cnat3", "em_cnat4"), row[3:]))})
    by_id = {row["id"]: row for row in parameters}
    for row in db.execute(_SQL["select_character_special_overrides"]):
        if row[0] not in by_id:
            raise ValueError(f"unknown special override character_id={row[0]}")
        by_id[row[0]]["special_override"] = {
            key: value for key, value in zip(
                ("em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"), row[1:])
            if value is not None}
    skills, effects, indexes = _read_libraries(db)
    stars = [{"rarity_id": row[0], "star_level": row[1]}
             for row in db.execute(_SQL["select_stars"])]
    return (characters, parameters, skills, effects, stars, collections), indexes


def read(path):
    with closing(_connect_readonly(path)) as db:
        db.execute(_SQL["begin_read"])
        return read_connection(db)


def has_model(path, model_id):
    with closing(_connect_readonly(path)) as db:
        return db.execute(_SQL["has_model"], (model_id,)).fetchone() is not None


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
                    skill = {**source, "id": next_id, "effect_id": next_id,
                             "name": f"ローカル必殺 {geo:02d}", "description": f"Local special type {geo:02d}."}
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
                db.execute(_SQL["insert_special_effect"], (
                    special_id, json.dumps(effect["param"], ensure_ascii=False, allow_nan=False)))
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
            for name in ("characters", "character_parameters", "skills", "skill_effects",
                         "specials", "special_effects", "stars", "skill_types", "special_types",
                         "character_special_overrides", "admin_mail_drafts"):
                db.execute(_SQL["create_" + name])
            db.executemany(_SQL["insert_character"], (
                (r["id"], r["name"], r["model_id"], r["rarity"], r["awake_model_id"],
                 collection[r["id"]]["collection_no"], int(collection[r["id"]].get("visible", True)))
                for r in characters))
            db.executemany(_SQL["insert_parameter"], (
                (r["id"], json.dumps(r["param"], ensure_ascii=False, allow_nan=False),
                 json.dumps(r["awake_param"], ensure_ascii=False, allow_nan=False),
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
                    (r["id"], json.dumps(r["param"], ensure_ascii=False, allow_nan=False))
                    for r in effects if r["kind"] == kind))
                db.executemany(_SQL["insert_" + kind + "_type"], ((i,) for i in indexes[kind]))
            db.executemany(_SQL["insert_star"], ((r["rarity_id"], r["star_level"]) for r in stars))
