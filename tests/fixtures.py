"""共享测试数据准备。"""

from game import character_definitions
from game import puzzle_rules
from database import definitions as definition_database
from admin.records import SQL
from admin.definitions import _available_skill, _missing_skills, _published_catalog, _skill_revision
import database
import database.core
import database.definitions
import database.inventory
import database.player


def open_pool(path, kind, keys):
    from admin import pools as pool_forms
    from database import gacha
    entries = [dict(id=k, weight=1) for k in keys]
    revision = gacha.pools_for(path, kind)["revision"]
    gacha.save_pools(path, kind, entries, revision, set(keys))
    config = pool_forms.gacha_config(path, kind)
    changes = dict(enabled=True, price=0, stock=0) if kind == "boss" else dict(enabled=True)
    pool_forms.update_gacha_config(path, changes, config["revision"], kind)


def create_saves(path, saves):
    database.player.initialize_saves(path)
    for user_id, character_id in saves:
        database.player.create_save(path, user_id, character_id)


def insert_wallet(path, user_id, money, anitama):
    with database.inventory.inventory_transaction(path, write=True) as transaction:
        transaction.create_wallet(user_id, money, anitama)
        transaction.commit()


def insert_evolution_item(path, user_id, item_id, count, timestamp, properties):
    with database.inventory.inventory_transaction(path, write=True) as transaction:
        transaction.add_gift_item(user_id, item_id, count, timestamp, properties)
        transaction.commit()


def update_wallet(path, user_id, money, anitama):
    with database.inventory.inventory_transaction(path, write=True) as transaction:
        transaction.update_wallet_balance(user_id, money, anitama)
        transaction.commit()


def add_skill_presets(path, expected):
    """Explicit, additive test setup. Existing effects, assignments and inventories stay intact."""
    if not isinstance(expected, list) or not expected or any(type(i) is not int for i in expected):
        raise ValueError("invalid skill preset selection")
    with database.core.connect(path) as db, db:
        db.execute(SQL["begin_write"])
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
        catalog = character_definitions.parse(*records, indexes=indexes)
        return _published_catalog(db, catalog)


def copy_skill(path, identifier, kind, source_id, expected):
    if type(identifier) is not int or not 0 <= identifier < 2 ** 31:
        raise ValueError("invalid skill identifier")
    if (type(source_id) is not int or not 0 <= source_id < 2 ** 31
            or kind not in ("skill", "special") or not isinstance(expected, str)):
        raise ValueError("invalid skill copy")
    with database.core.connect(path) as db, db:
        db.execute(SQL["begin_write"])
        records, indexes = definition_database.read_connection(db)
        source = next((row for row in records[2] if row["id"] == source_id and row["kind"] == kind), None)
        if source is None:
            raise LookupError("source skill not found")
        effects = {row["id"]: row for row in records[3]}
        if _skill_revision(source, effects) != expected:
            raise ValueError("source skill changed since it was loaded")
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
        return _published_catalog(db, catalog)


def replace_catalog(path, records, indexes):
    """Replace definitions only in a disposable MySQL test schema."""
    from database import definition_fields as fields
    if not path.mysql.database.startswith("isolated_"):
        raise ValueError("expected a disposable schema")
    _SQL = definition_database._SQL
    characters, parameters, skills, effects, stars, collections, _ = records
    collection = {row["id"]: row for row in collections}
    with database.core.connect(path) as db, db:
        for table in ("characters", "character_models", "character_skills", "character_parameters",
                      "character_special_overrides",
                      "skills", "specials", "skill_effects", "special_effects", "stars",
                      "skill_types", "special_types"):
            db.execute(f"DELETE FROM {table}")
        db.executemany(_SQL["insert_character"], (
            (r["id"], r["name"], r["star_id"], collection[r["id"]]["collection_no"])
            for r in characters))
        db.executemany(_SQL["insert_character_model"], (
            (r["id"], r["model_id"], r["awake_model_id"], r["costume_model_id"]) for r in characters))
        db.executemany(_SQL["insert_parameter"], (
            (r["id"], *(r["param"][key] for key in fields.CHARACTER_VALUES),
             *(r["awake_param"][key] for key in fields.AWAKE_VALUES)) for r in parameters))
        db.executemany(_SQL["insert_character_skills"], (
            (r["id"], *(r["skill_ids"][key] for key in ("em_spat", "em_cnat", "em_cnat2",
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


def publish_rarities(db, catalog):
    with database.core.connect(db) as session, session:
        for key, record in catalog.items():
            star = record["param"]["rarity_id"]
            session.execute("UPDATE characters SET star_id=? WHERE id=?", (star, key))


def publish_campaign(db, areas):
    from tools.campaign_data import store_campaign
    with database.core.connect(db) as conn, conn:
        store_campaign(conn, areas)


def publish_story(db, source):
    from tools import story_data
    from tools.character_data import story_actors
    import json
    parts, actors = story_data.schedule(source)
    with database.core.connect(db) as session, session:
        session.execute("DELETE FROM story_schedule")
        session.execute("DELETE FROM story_actors")
        session.executemany("INSERT INTO story_schedule VALUES (?,?,?)",
                            [(key, pos, json.dumps(value)) for pos, (key, value) in enumerate(parts.items())])
        session.executemany("INSERT INTO story_actors VALUES (?,?)",
                            [(key, json.dumps(value)) for key, value in (story_actors.ACTORS | actors).items()])


def trace_sql(session, statements):
    from unittest.mock import patch
    query = session._query

    def record(sql, *args, **kwargs):
        statements.append(sql)
        return query(sql, *args, **kwargs)

    return patch.object(session, "_query", side_effect=record)
