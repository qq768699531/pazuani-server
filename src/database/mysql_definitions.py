"""Publish the reviewed seed into empty MySQL definition tables."""

from collections import Counter
import json
from pathlib import Path

from sqlalchemy import MetaData, inspect, select

from . import core
from .rows import Definition
from .tables import MODELS


SEED = Path(__file__).with_name("seed.json")
_SQL = core.load_statements(Path(__file__).with_suffix(".sql"))
TABLES = {name for name, model in MODELS.items() if issubclass(model, Definition)}
CHARACTER_RULES = {"character_appearances", "battle_profiles", "evolution_routes", "evolution_recipes"}
GAME_RULES = {"normal_campaign", "awakening_rules", "quest_map_override"}


def seed_data():
    data = json.loads(SEED.read_bytes())
    if data.keys() != TABLES:
        raise ValueError("unexpected seed tables")
    return data


def import_catalog(pool, *, check_only=False):
    return _import_tables(pool, TABLES, None if check_only else _SQL["publish_catalog"])


def import_game_rules(pool, missing):
    """整组建表，拒绝覆盖已有定义或接续未完成的导入。"""
    if missing not in (GAME_RULES, GAME_RULES | CHARACTER_RULES):
        raise ValueError("expected a complete group of missing game rule tables")
    return _import_tables(pool, missing, _SQL["publish_game_rules"] if missing == GAME_RULES else _SQL["publish_rules"])


def _import_tables(pool, tables, publish):
    source = seed_data()
    data = {}
    for name in sorted(tables):
        model = MODELS[name]
        entry = source[name]
        if entry["columns"] is not None and tuple(entry["columns"]) != model.columns():
            raise ValueError(f"definition column mismatch in {name}")
        data[name] = [model(*row) for row in entry["rows"]]

    with pool.engine.begin() as conn:
        existing = set(inspect(conn).get_table_names())
        if publish is None:
            if not tables <= existing:
                raise ValueError("incomplete definition tables")
            targets = {name: MODELS[name].__table__ for name in data}
        else:
            if any(name.removeprefix("pending_") in tables for name in existing):
                raise ValueError("existing definitions or unfinished import")
            pending = MetaData()
            targets = {name: MODELS[name].__table__.to_metadata(pending, name=f"pending_{name}")
                       for name in data}
            pending.create_all(conn, checkfirst=False)
        for name, rows in data.items():
            target = targets[name]
            if publish and rows:
                conn.execute(target.insert(), [row.record() for row in rows])
            if Counter(row.values() for row in rows) != Counter(conn.execute(select(target))):
                raise ValueError(f"definition mismatch in {name}")
        if publish:
            # MySQL 的一次 RENAME TABLE 原子发布整组，不能逐表替换。
            conn.exec_driver_sql(publish)
    return {name: len(rows) for name, rows in data.items()}
