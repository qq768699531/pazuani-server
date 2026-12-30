"""MySQL 8 player and definition store with shared transactions."""
from contextlib import contextmanager
from functools import lru_cache
import ipaddress
import json
import re
import threading

import pymysql
from pymysql.constants import CLIENT
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from . import core, mysql_definitions, tables
from .access import ReadAccess, WriteAccess, compile_query, locked_select
from .rows import Column, Row, schema

MYSQL = core._STATEMENTS
TABLES = set(tables.MODELS)
PLAYER_TABLES = TABLES - mysql_definitions.TABLES
_WRITES = {"begin_write", "begin_write_transaction"}
_READS = {"begin_read", "inventory_transaction_01", "begin_pool_snapshot", "begin_gift_snapshot"}
PRIMARY = "pazuani"
BACKUP = "pazuani-backup"


@lru_cache(maxsize=1024)
def _bind(sql):
    """Translate numbered and anonymous parameters, never their values."""
    indexes = []
    def marker(match):
        index = int(match[1]) - 1 if match[1] else max(indexes, default=-1) + 1
        indexes.append(index)
        return "%s"
    query = re.sub(r"\?(\d*)", marker, sql.replace("%", "%%"))
    return query, indexes


def verify_columns(cur):
    # 一次读取整库元数据。Directus 的不可见虚拟列不属于游戏的读写字段。
    cur.execute("""SELECT c.table_name,c.column_name,c.column_type,c.is_nullable,c.column_default,
                          c.extra,s.seq_in_index
                   FROM information_schema.columns c
                   LEFT JOIN information_schema.statistics s
                     ON s.table_schema=c.table_schema AND s.table_name=c.table_name
                     AND s.column_name=c.column_name AND s.index_name='PRIMARY'
                   WHERE c.table_schema=DATABASE()
                   ORDER BY c.table_name,c.ordinal_position""")
    actual = {name: [] for name in tables.MODELS}
    for name, column, sql_type, nullable, default, extra, key in cur:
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
        with self.lease() as db, db.cursor() as cur:
            self._check_instance(cur)
            cur.execute("SELECT table_name,engine FROM information_schema.tables WHERE table_schema=DATABASE()")
            tables = game_tables(cur.fetchall())
            if set(tables) != TABLES or any(v != "InnoDB" for v in tables.values()):
                raise ValueError("unexpected or incomplete MySQL schema")
            verify_columns(cur)
            cur.execute("SELECT 1 FROM story_edits WHERE id=1")
            if not cur.fetchone():
                raise ValueError("missing story settings")

    def _check_instance(self, cur):
        cur.execute("SELECT DATABASE(), VERSION()")
        name, version = cur.fetchone()
        if name != self.database or not version.startswith("8."):
            raise ValueError("unexpected MySQL instance")

    def _initialize(self):
        if self.database not in (PRIMARY, "pazuani_test"):
            raise ValueError("unexpected initialization target")
        with self.lease() as db, db.cursor() as cur:
            self._check_instance(cur)
            cur.execute("SELECT table_name,engine FROM information_schema.tables WHERE table_schema=DATABASE()")
            tables = game_tables(cur.fetchall())
        if not tables:
            from .evolution_materials import initial_rows
            from .tables import GiftMaterials, MODELS
            with self.engine.begin() as conn:
                Row.metadata.create_all(conn, tables=[MODELS[name].__table__ for name in sorted(PLAYER_TABLES)],
                                        checkfirst=False)
                conn.execute(GiftMaterials.__table__.insert(),
                             [GiftMaterials(*row).record() for row in initial_rows()])
        if not tables or (set(tables) == PLAYER_TABLES and set(tables.values()) == {"InnoDB"}):
            mysql_definitions.import_catalog(self)


class _Reader(ReadAccess):
    def __init__(self, session, shared):
        self.session = session
        self.shared = shared
        self.lock = "share" if shared else None
        self._query = session._query

    def reader(self):
        # 首页传入的已是只读视图，嵌套读取沿用同一快照和锁级别。
        return self

    def execute(self, sql, args=()):
        if not isinstance(sql, str):
            if not sql.is_select:
                raise ValueError("expected SELECT")
            return self.session.expression(sql, self.lock)
        query = MYSQL.get(getattr(sql, "name", None), sql)
        if not query.lstrip().upper().startswith("SELECT"):
            raise ValueError("expected SELECT")
        return self.session._query(locked_select(query, self.lock), args)


class Session(WriteAccess):
    @property
    def lock(self):
        return "update" if self.write else None

    statements = MYSQL

    def __init__(self, db):
        self.db = db
        self.write = False
        self._grant_stars = {}

    def check_grant_star(self, key, star):
        # Only cache rows protected by this transaction's shared locks.
        if key not in self._grant_stars:
            row = self.reader(shared=True).execute(core._sql("grant_character_star"), (key,)).fetchone()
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
        return _Reader(self, shared)

    def _query(self, sql, args=(), *, many=False):
        query, indexes = _bind(sql)
        cur = self.db.cursor()
        def bind(row):
            values = row.values() if isinstance(row, Row) else row
            return tuple(values[i] for i in indexes)

        if many:
            cur.executemany(query, [bind(row) for row in args])
        else:
            cur.execute(query, bind(args))
        return cur

    def expression(self, sql, lock):
        stmt = compile_query(sql, lock)
        params = stmt.params
        return self._query(str(stmt).rstrip(), tuple(params[key] for key in stmt.positiontup))

    def executemany(self, sql, args):
        return self.execute(sql, args, many=True)

    def execute(self, sql, args=(), *, many=False):
        if not isinstance(sql, str):
            if args or many:
                raise TypeError("bind expression values on the statement")
            return self.expression(sql, self.lock)
        key = getattr(sql, "name", None)
        if key in _WRITES or key in _READS:
            self.begin(write=key in _WRITES)
            return
        query = MYSQL.get(key, sql)
        if (self.write and query.lstrip().upper().startswith("SELECT")
                # Missing public IDs must not gap-lock the next registration.
                and key not in {"gift_inventory_materials", "friend_public_id"}):
            query = locked_select(query, self.lock)

        if key in ("create_save_01", "account_display_name_initialize"):
            user = args[0]
            if re.fullmatch(r"[1-9][0-9]{8}", user):
                self._query(MYSQL["ensure_account"], (user,))
        try:
            return self._query(query, args, many=many)
        except pymysql.Error as exc:
            if key == "create_mobage_account" and exc.args[0] in (1062, 1264, 1467, 167):
                raise LookupError("Mobage user ID range exhausted") from None
            raise
