"""Import reviewed SQLite definitions once. Never replace published MySQL data."""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from . import definitions
from .paths import DatabasePaths

DDL = [part.strip() for part in Path(__file__).with_suffix(".sql").read_text(encoding="utf8").split(";")
       if part.strip()]
TABLES = {sql.split()[2] for sql in DDL}
EXTRA = {"monster_definitions", "resource_only_characters", "skill_type_labels"}
STORY = {"story_schedule", "story_actors", "story_edits"}


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def source_rows(db, source):
    from game import story_progress
    from . import story_store
    from game import story_actors

    available = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not definitions._REQUIRED_TABLES <= available or available - TABLES or available & STORY:
        raise ValueError("unexpected definition tables")
    result = {}
    columns = {}
    for table in sorted(TABLES - STORY):
        if table not in available:
            if table not in EXTRA:
                raise ValueError("missing definition table")
            result[table] = []
            continue
        cursor = db.execute(f"SELECT * FROM `{table}`")
        columns[table] = [field[0] for field in cursor.description]
        rows = cursor.fetchall()
        if table in definitions._RULE_TABLES:
            definitions._decode_rule_rows(rows)
            rows = [(path, kind, encode(value)) for path, kind, value in rows]
        result[table] = rows
    schedule, roles = story_progress.schedule(source.with_name("story_v63000.json"))
    changes = story_store.edits(DatabasePaths(source.with_name("users.sqlite"), source))
    result["story_schedule"] = [(key, i, encode(row)) for i, (key, row) in enumerate(schedule.items())]
    result["story_actors"] = [(key, encode(row)) for key, row in (story_actors.ACTORS | roles).items()]
    result["story_edits"] = [(1, changes["revision"], encode(changes))]
    return result, columns


def import_catalog(pool, source, *, check_only=False):
    source = Path(source).resolve(strict=True)
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if definitions._validated_version(db, source, definitions.SCHEMA_VERSION) != definitions.SCHEMA_VERSION:
            raise ValueError("unexpected definition version")
        data, columns = source_rows(db, source)
    with pool.lease() as conn, conn.cursor() as cur:
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()")
        existing = {row[0] for row in cur}
        if check_only:
            if not TABLES <= existing:
                raise ValueError("incomplete definition tables")
            prefix = ""
        else:
            prefix = "pending_"
            if existing & (TABLES | {prefix + name for name in TABLES}):
                raise ValueError("existing definitions or unfinished import")
            for sql in DDL:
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
                f"`{prefix}{name}` TO `{name}`" for name in sorted(TABLES)))
    return {name: len(rows) for name, rows in data.items()}
