"""Publish the reviewed seed into empty MySQL definition tables."""

from collections import Counter
import json
from pathlib import Path

SEED = Path(__file__).with_name("seed.json")
DDL = [part.strip() for part in Path(__file__).with_suffix(".sql").read_text(encoding="utf8").split(";")
       if part.strip()]
TABLES = {sql.split()[2] for sql in DDL}
CHARACTER_RULES = {"character_appearances", "battle_profiles", "evolution_routes", "evolution_recipes"}
GAME_RULES = {"normal_campaign", "awakening_rules", "quest_map_override"}


def seed_data():
    data = json.loads(SEED.read_bytes())
    if data.keys() != TABLES:
        raise ValueError("unexpected seed tables")
    return data


def import_catalog(pool, *, check_only=False):
    return _import_tables(pool, TABLES, check_only=check_only)


def import_game_rules(pool, missing):
    """整组建表，拒绝覆盖已有定义或接续未完成的导入。"""
    if missing not in (GAME_RULES, GAME_RULES | CHARACTER_RULES):
        raise ValueError("expected a complete group of missing game rule tables")
    return _import_tables(pool, missing, check_only=False)


def _import_tables(pool, tables, *, check_only):
    source = seed_data()
    seed = {key: source[key] for key in sorted(tables)}
    data = {key: [tuple(row) for row in entry["rows"]] for key, entry in seed.items()}
    columns = {key: entry["columns"] for key, entry in seed.items() if entry["columns"]}
    with pool.lease() as conn, conn.cursor() as cur:
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()")
        existing = {row[0] for row in cur}
        if check_only:
            if not tables <= existing:
                raise ValueError("incomplete definition tables")
            prefix = ""
        else:
            prefix = "pending_"
            if existing & (tables | {prefix + name for name in tables}):
                raise ValueError("existing definitions or unfinished import")
            for sql in DDL:
                if sql.split()[2] not in tables:
                    continue
                cur.execute(sql.replace("CREATE TABLE ", "CREATE TABLE " + prefix, 1))
        for table, rows in data.items():
            name = prefix + table
            if table in columns:
                cur.execute(f"SELECT * FROM `{name}` LIMIT 0")
                if columns[table] != [field[0] for field in cur.description]:
                    raise ValueError(f"definition column mismatch in {table}")
            if not check_only and rows:
                markers = ",".join(["%s"] * len(rows[0]))
                cur.executemany(f"INSERT INTO `{name}` VALUES ({markers})", rows)
            cur.execute(f"SELECT * FROM `{name}`")
            if Counter(rows) != Counter(cur.fetchall()):
                raise ValueError(f"definition mismatch in {table}")
        if not check_only:
            conn.commit()
            cur.execute("RENAME TABLE " + ", ".join(
                f"`{prefix}{name}` TO `{name}`" for name in sorted(tables)))
    return {name: len(rows) for name, rows in data.items()}
