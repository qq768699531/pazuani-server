"""MySQL 8 player and definition store with shared transactions."""

import ipaddress
import json
import re
import threading
from contextlib import contextmanager

import pymysql
from pymysql.constants import CLIENT
from sqlalchemy import and_, column, create_engine, func, select, table
from sqlalchemy.pool import NullPool

from . import core, mysql_definitions, tables
from .access import ReadAccess, WriteAccess
from .rows import Column, Row, schema

TABLES = set(tables.MODELS)
PLAYER_TABLES = TABLES - mysql_definitions.TABLES
PRIMARY = "pazuani"
BACKUP = "pazuani-backup"


_TABLES = table("tables", column("table_schema"), column("table_name"), column("engine"),
                schema="information_schema")
_COLUMNS = table("columns", column("table_schema"), column("table_name"), column("column_name"),
                 column("column_type"), column("is_nullable"), column("column_default"),
                 column("extra"), column("ordinal_position"), schema="information_schema")
_INDEXES = table("statistics", column("table_schema"), column("table_name"), column("column_name"),
                 column("index_name"), column("seq_in_index"), schema="information_schema")


def verify_columns(db):
    # 一次读取整库元数据。Directus 的不可见虚拟列不属于游戏的读写字段。
    c, s = _COLUMNS.c, _INDEXES.c
    stmt = (select(c.table_name, c.column_name, c.column_type, c.is_nullable, c.column_default,
                   c.extra, s.seq_in_index)
            .outerjoin(_INDEXES, and_(s.table_schema == c.table_schema, s.table_name == c.table_name,
                                     s.column_name == c.column_name, s.index_name == "PRIMARY"))
            .where(c.table_schema == func.database()).order_by(c.table_name, c.ordinal_position))
    actual = {name: [] for name in tables.MODELS}
    for name, column, sql_type, nullable, default, extra, key in db.execute(stmt):
        if name not in actual or ("VIRTUAL GENERATED" in extra and "INVISIBLE" in extra):
            continue
        actual[name].append(Column(column, sql_type, nullable == "YES", default, "auto_increment" in extra, key))
    errors = []
    for name, model in tables.MODELS.items():
        expected = list(schema(model))
        if actual[name] == expected:
            continue
        found = {field.name: field for field in actual[name]}
        if tuple(found) != model.columns():
            errors.append(f"{name} columns: {tuple(found)}")
        for field in expected:
            if found.get(field.name) != field:
                errors.append(f"{name}.{field.name}: expected {field}, got {found.get(field.name)}")
    if errors:
        raise ValueError("\n".join(errors))


def directus_table(name):
    return name.startswith("directus_") or name == "ai_prompts"


def game_tables(rows):
    """Only explicit provisioning/check commands inspect the database schema."""
    return {name: engine for name, engine in rows if not directus_table(name)}


# 游戏和管理端共享本机主库。异步恢复副本可能落后，不能用它处理读取或故障时自动切换。
def _loopback(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def mysql_options(config, password):
    if not isinstance(config, dict) or set(config) - {"port"} != {"host", "user"}:
        raise ValueError("mysql.json requires host and user")
    host, port, user = config["host"], config.get("port", 3306), config["user"]
    if (not isinstance(host, str) or not _loopback(host)
            or not isinstance(user, str) or not user.strip() or not password
            or type(port) is not int or not 1 <= port <= 65535):
        raise ValueError("invalid MySQL settings")
    return dict(host=host, port=port, user=user, password=password, database=PRIMARY)


class Pool:
    """Bound concurrent leases. Discard broken connections without replaying writes."""
    def __init__(self, *, host, port, database, user, password, limit=10):
        if not password or not 1 <= limit <= 10:
            raise ValueError("invalid MySQL settings")
        if not _loopback(host):
            raise ValueError("game MySQL must use a loopback address")
        self.database = database
        self._options = dict(host=host, port=port, user=user, password=password,
                             database=database, charset="utf8mb4", autocommit=False,
                             init_command="SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ",
                             connect_timeout=6, read_timeout=20, write_timeout=20,
                             client_flag=CLIENT.FOUND_ROWS)
        self.engine = create_engine("mysql+pymysql://", connect_args=self._options,
                                    poolclass=NullPool, hide_parameters=True)
        self._idle = []
        self._available = limit
        self._condition = threading.Condition()
        self._closed = False

    @classmethod
    def from_runtime(cls, runtime):
        private = runtime / "private"
        config = json.loads((private / "mysql.json").read_text(encoding="utf-8-sig"))
        password = (private / "mysql-password.txt").read_text(encoding="utf-8-sig").rstrip("\r\n")
        return cls(**mysql_options(config, password))

    @contextmanager
    def lease(self):
        with self._condition:
            if not self._condition.wait_for(lambda: self._closed or self._available > 0, timeout=10):
                raise core.StorageError("MySQL pool busy")
            if self._closed:
                raise core.StorageError("MySQL pool closed")
            self._available -= 1
            db = self._idle.pop() if self._idle else None
        try:
            if db is not None:
                try:
                    db.ping(reconnect=False)
                except pymysql.Error:
                    if db.open:
                        db.close()
                    db = None
            if db is None:
                db = pymysql.connect(**self._options)
            with self._condition:
                if self._closed:
                    raise core.StorageError("MySQL pool closed")
            yield db
            # SELECT can leave a repeatable-read snapshot even without a status flag.
            db.rollback()
            with self._condition:
                if not self._closed and len(self._idle) < 5:
                    self._idle.append(db)
                    db = None
        except pymysql.Error as exc:
            category = core.StorageConflict if isinstance(exc, pymysql.IntegrityError) else core.StorageError
            raise category(f"MySQL error {exc.args[0]}") from None
        finally:
            try:
                if db is not None and db.open:
                    db.close()
            finally:
                with self._condition:
                    self._available += 1
                    self._condition.notify()

    def close(self):
        """Stop admission immediately. In-flight borrowers close their own connections."""
        with self._condition:
            self._closed = True
            idle, self._idle = self._idle, []
            self._condition.notify_all()
        for db in idle:
            db.close()

    @contextmanager
    def connection(self):
        with self.lease() as db:
            yield Session(db)

    def verify(self, *, initialize=False):
        if initialize:
            self._initialize()
        with self.connection() as db:
            engines = self.inspect_tables(db)
            if set(engines) != TABLES or any(v != "InnoDB" for v in engines.values()):
                raise ValueError("unexpected or incomplete MySQL schema")
            verify_columns(db)
            story, campaign = db.execute(select(
                select(tables.StoryEdits.id).where(tables.StoryEdits.id == 1).exists(),
                select(tables.NormalCampaign.area_id).exists(),
            )).fetchone()
            if not story:
                raise ValueError("missing story settings")
            if not campaign:
                raise ValueError("missing game rules")

    def inspect_tables(self, db):
        name, version = db.execute(select(func.database(), func.version())).fetchone()
        if name != self.database or not version.startswith("8."):
            raise ValueError("unexpected MySQL instance")
        c = _TABLES.c
        return game_tables(db.execute(select(c.table_name, c.engine).where(c.table_schema == func.database())))

    def _initialize(self):
        if self.database not in (PRIMARY, "pazuani_test"):
            raise ValueError("unexpected initialization target")
        with self.connection() as db:
            engines = self.inspect_tables(db)
        if not engines:
            from .evolution_materials import initial_rows
            from .tables import GiftMaterials, MODELS
            with self.engine.begin() as conn:
                Row.metadata.create_all(conn, tables=[MODELS[name].__table__ for name in sorted(PLAYER_TABLES)],
                                        checkfirst=False)
                conn.execute(GiftMaterials.__table__.insert(),
                             [GiftMaterials(*row).record() for row in initial_rows()])
        if not engines or (set(engines) == PLAYER_TABLES and set(engines.values()) == {"InnoDB"}):
            mysql_definitions.import_catalog(self)


class _Reader(ReadAccess):
    def __init__(self, session, shared):
        self.lock = "share" if shared else None
        self._query = session._query

    def execute(self, statement):
        if not getattr(statement, "is_select", False):
            raise ValueError("expected SELECT")
        return super().execute(statement)

    def reader(self):
        # 首页传入的已是只读视图，嵌套读取沿用同一快照和锁级别。
        return self


class Session(WriteAccess):
    @property
    def lock(self):
        return "update" if self.write else None

    def __init__(self, db):
        self.db = db
        self.write = False
        self._grant_stars = {}

    def check_grant_star(self, key, star):
        # Only cache rows protected by this transaction's shared locks.
        if key not in self._grant_stars:
            row = self.reader(shared=True).fetch(tables.Characters, tables.Characters.star_id, id=key).fetchone()
            if row is None:
                raise LookupError("character definition missing")
            self._grant_stars[key] = row[0]
        if self._grant_stars[key] != star:
            raise LookupError("character rarity changed during grant")

    def __enter__(self):
        return self

    def __exit__(self, kind, error, trace):
        if kind is None:
            self.commit()
        else:
            self.rollback()

    def begin(self, *, write=False):
        # PyMySQL 已关闭自动提交，首条语句开启事务。
        self.write = write

    def commit(self):
        self.db.commit()
        self._grant_stars.clear()
        self.write = False

    def rollback(self):
        self.db.rollback()
        self._grant_stars.clear()
        self.write = False

    def reader(self, *, shared=False):
        """默认复用事务快照。发放等需要稳定配置的操作显式持有共享锁。"""
        return _Reader(self, shared)

    def _query(self, sql, args=(), *, many=False):
        cursor = self.db.cursor()
        if many:
            cursor.executemany(sql, [row.values() if isinstance(row, Row) else row for row in args])
        else:
            cursor.execute(sql, args)
        return cursor

    def execute(self, statement, args=()):
        if isinstance(statement, str):
            return self._query(statement, args)
        return super().execute(statement)

    def executemany(self, statement, rows):
        return self._query(statement, rows, many=True)

    def ensure_account(self, user):
        if re.fullmatch(r"[1-9][0-9]{8}", user):
            self.add(tables.MobageAccounts(int(user)), ignore=True)

    def create_save(self, user, character):
        self.ensure_account(user)
        return self.add(tables.PlayerSaves(user, character), ignore=True)

    def allocate_account(self):
        try:
            return self.add(tables.MobageAccounts(None))
        except pymysql.Error as exc:
            if exc.args[0] in (1062, 1264, 1467, 167):
                raise LookupError("Mobage user ID range exhausted") from None
            raise
