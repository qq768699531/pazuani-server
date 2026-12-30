"""Offline definition tools use the configured MySQL schema and session-private seed tables."""
from contextlib import closing, contextmanager
from pathlib import Path

from sqlalchemy import DDL, MetaData, select

from database import core, tables
from database.access import compile_query
from database.mysql_store import Pool, Session
from database.paths import MySQLDatabase
from tools.mysql_definitions import seed_data


class ResearchSession(Session):
    """仅离线导入、资料核对和隔离测试需要直接执行脚本语句。"""

    def execute(self, statement, args=()):
        if isinstance(statement, str):
            return self._query(statement, args)
        return super().execute(statement)

    def executemany(self, statement, rows):
        return self._query(statement, rows, many=True)


class ResearchPool(Pool):
    @contextmanager
    def connection(self):
        with self.lease() as db:
            yield ResearchSession(db)


@contextmanager
def configured(runtime):
    runtime = Path(runtime).resolve()
    with closing(ResearchPool.from_runtime(runtime)) as pool:
        pool.verify()
        yield MySQLDatabase(pool, runtime, runtime)


_CATALOG = (tables.Characters, tables.CharacterModels, tables.CharacterParameters, tables.CharacterSkills)
_SEED = MetaData()
SEED_TABLES = {m: m.__table__.to_metadata(_SEED, name=f"seed_{m.__tablename__}") for m in _CATALOG}


@contextmanager
def research_transaction(database):
    seed = seed_data()
    with core.connect(database) as session:
        created = []
        try:
            dialect = database.mysql.engine.dialect
            for model, target in SEED_TABLES.items():
                source = dialect.identifier_preparer.format_table(model.__table__)
                create = DDL("CREATE TEMPORARY TABLE %(fullname)s LIKE %(source)s", context={"source": source})
                session.execute(str(create.against(target).compile(dialect=dialect)))
                created.append(target)
                rows = seed[model.__tablename__]["rows"]
                session.executemany(str(compile_query(target.insert(), None)), rows)
            session.commit()
            for model in _CATALOG:
                session.execute(select(model.id).order_by(model.id).with_for_update())
            yield session
        finally:
            session.rollback()
            for target in created:
                drop = DDL("DROP TEMPORARY TABLE %(fullname)s").against(target)
                session.execute(str(drop.compile(dialect=dialect)))


def pristine_characters(db, *, allow_displaced=False):
    # 按主键逐表比较，避免对含长文本的整份图鉴做集合运算。换位导入单独核对名称和立绘。
    key = tables.Characters.id
    query = select(key)
    displaced = {tables.Characters: "name", tables.CharacterModels: "model_id"} if allow_displaced else {}
    for model, seed in SEED_TABLES.items():
        live = model.__table__
        if model is not tables.Characters:
            query = query.join(live, live.c.id == key)
        query = query.join(seed, seed.c.id == key).where(*(
            col.is_not_distinct_from(seed.c[col.name]) for col in live.c
            if not col.primary_key and col.name != displaced.get(model)))
    return {identifier for identifier, in db.execute(query)}


def character_fields(db, key, *, seed=False):
    """Compare research results against a single card, including its skill assignments."""
    c, m, p, k = (SEED_TABLES[t].c if seed else t.__table__.c for t in _CATALOG)
    query = (select(c.name.label("em_name"), c.star_id, m.model_id, *p,
                    k.special_id, k.skill_1, k.skill_2, k.skill_3, k.skill_4)
             .select_from(c.id.table).join(m.id.table, c.id == m.id)
             .join(p.id.table, c.id == p.id).join(k.id.table, c.id == k.id).where(c.id == key))
    return next(db.mappings(query))


def apply_fields(db, key, changes):
    """Apply verified edits to their owning tables within the research transaction."""
    groups = {}
    for field, value in changes.items():
        if field in ("em_name", "star_id"):
            table = tables.Characters
            field = "name" if field == "em_name" else field
        elif field in ("special_id", "skill_1", "skill_2", "skill_3", "skill_4"):
            table = tables.CharacterSkills
        else:
            table = tables.CharacterParameters
        groups.setdefault(table, {})[field] = value
    for table, values in groups.items():
        db.change(table, values, id=key)
