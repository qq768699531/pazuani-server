"""Offline definition tools use the configured MySQL schema and session-private seed tables."""
from contextlib import closing, contextmanager
from pathlib import Path

from database import core
from database.mysql_definitions import seed_data
from database.mysql_store import Pool
from database.paths import MySQLDatabase


@contextmanager
def configured(runtime):
    runtime = Path(runtime).resolve()
    with closing(Pool.from_runtime(runtime)) as pool:
        pool.verify()
        yield MySQLDatabase(pool, runtime, runtime)


@contextmanager
def research_transaction(database):
    seed = seed_data()
    with core.connect(database) as session:
        created = []
        try:
            for table in ("characters", "character_models", "character_parameters", "character_skills"):
                session.execute(f"CREATE TEMPORARY TABLE seed_{table} LIKE {table}")
                created.append(table)
                markers = ",".join("?" for _ in seed[table]["columns"])
                session.executemany(f"INSERT INTO seed_{table} ({','.join(seed[table]['columns'])}) VALUES ({markers})", seed[table]["rows"])
            session.commit()
            for table in created:
                session.execute(f"SELECT id FROM {table} ORDER BY id FOR UPDATE")
            yield session
        finally:
            session.rollback()
            for table in created:
                session.execute(f"DROP TEMPORARY TABLE seed_{table}")


def pristine_characters(db, *, allow_displaced=False):
    """Ignore display flags. Group imports check displaced names and portraits separately."""
    def selection(prefix):
        identity = "" if allow_displaced else "c.name,m.model_id,"
        return f"""SELECT {identity}c.star_id,c.collection_no,m.awake_model_id,m.costume_model_id,
                          p.*,k.special_id,k.skill_1,k.skill_2,k.skill_3,k.skill_4
                   FROM {prefix}characters c JOIN {prefix}character_models m USING(id)
                   JOIN {prefix}character_parameters p USING(id)
                   JOIN {prefix}character_skills k USING(id)"""

    return {row[0] for row in db.execute(
        f"SELECT id FROM ({selection('')} INTERSECT {selection('seed_')}) AS matching")}


def character_fields(db, key, *, seed=False):
    """Compare research results against a single card, including its skill assignments."""
    prefix = "seed_" if seed else ""
    cursor = db.execute(f"""SELECT c.name AS em_name,c.star_id,m.model_id,p.*,k.special_id,
                                   k.skill_1,k.skill_2,k.skill_3,k.skill_4
                            FROM {prefix}characters c JOIN {prefix}character_models m USING(id)
                            JOIN {prefix}character_parameters p USING(id)
                            JOIN {prefix}character_skills k USING(id) WHERE c.id=?""", (key,))
    return dict(zip((column[0] for column in cursor.description), cursor.fetchone()))


def apply_fields(db, key, changes):
    """Apply verified edits to their owning tables within the research transaction."""
    groups = {}
    for field, value in changes.items():
        if field in ("em_name", "star_id"):
            table = "characters"
            field = "name" if field == "em_name" else field
        elif field in ("special_id", "skill_1", "skill_2", "skill_3", "skill_4"):
            table = "character_skills"
        else:
            table = "character_parameters"
        groups.setdefault(table, {})[field] = value
    for table, values in groups.items():
        columns = ",".join(f"{column}=?" for column in values)
        db.execute(f"UPDATE {table} SET {columns} WHERE id=?", (*values.values(), key))
