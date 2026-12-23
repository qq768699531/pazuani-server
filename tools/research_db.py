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
            for table in ("characters", "character_parameters"):
                session.execute(f"CREATE TEMPORARY TABLE seed_{table} LIKE {table}")
                created.append(table)
                markers = ",".join("?" for _ in seed[table]["columns"])
                session.executemany(f"INSERT INTO seed_{table} VALUES ({markers})", seed[table]["rows"])
            session.commit()
            session.execute("SELECT id FROM characters ORDER BY id FOR UPDATE")
            session.execute("SELECT id FROM character_parameters ORDER BY id FOR UPDATE")
            yield session
        finally:
            session.rollback()
            for table in created:
                session.execute(f"DROP TEMPORARY TABLE seed_{table}")


def parameter_columns(db):
    return [field[0] for field in db.execute("SELECT * FROM character_parameters LIMIT 0").description]
