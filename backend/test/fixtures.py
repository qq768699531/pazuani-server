"""共享测试数据准备。"""

from game import character_definitions
from game import puzzle_rules
from database import definitions as definition_database
from database.admin_definitions import _STATEMENTS, _available_skill, _missing_skills, _skill_revision
import database
from pathlib import Path
import database.core
import database.definitions
import database.inventory
import database.player
from database.paths import DatabasePaths


def two_databases(directory):
    path = Path(directory)
    paths = DatabasePaths(path / "users.sqlite", path / "definitions.sqlite")
    database.definitions.initialize(paths.definitions)
    database.core.initialize_user_database(paths.users)
    return paths


def open_pool(path, kind, keys):
    from database import admin_player, gacha
    entries = [dict(id=k, weight=1) for k in keys]
    revision = gacha.pools_for(path, kind)["revision"]
    gacha.save_pools(path, kind, entries, revision, set(keys))
    config = admin_player.gacha_config(path, kind)
    changes = dict(enabled=True, price=0, stock=0) if kind == "boss" else dict(enabled=True)
    admin_player.update_gacha_config(path, changes, config["revision"], kind)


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
        db.execute(_STATEMENTS["begin_write"])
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


def copy_skill(path, identifier, kind, source_id, expected):
    if type(identifier) is not int or not 0 <= identifier < 2 ** 31:
        raise ValueError("invalid skill identifier")
    if (type(source_id) is not int or not 0 <= source_id < 2 ** 31
            or kind not in ("skill", "special") or not isinstance(expected, str)):
        raise ValueError("invalid skill copy")
    with database.core.connect(path) as db, db:
        db.execute(_STATEMENTS["begin_write"])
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
        return catalog
