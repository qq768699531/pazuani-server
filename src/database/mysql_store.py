"""MySQL 8 player and definition store with shared transactions."""
from contextlib import contextmanager
from functools import lru_cache
import ipaddress
import json
import re
import threading

import pymysql
from pymysql.constants import CLIENT

from . import core, mysql_definitions

MYSQL = core._STATEMENTS
SCHEMA = [part.strip() for sql in MYSQL.values() if sql.startswith("CREATE TABLE")
          for part in sql.split(";") if part.strip()]
PLAYER_TABLES = {sql.split()[5] for sql in SCHEMA}
TABLES = PLAYER_TABLES | mysql_definitions.TABLES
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
            cur.execute("SELECT column_name, data_type, is_nullable, column_default "
                        "FROM information_schema.columns WHERE table_schema=DATABASE() "
                        "AND table_name='mail_rewards' AND column_name IN ('item_id','item_num')")
            if set(cur.fetchall()) != {("item_id", "bigint", "YES", None), ("item_num", "bigint", "NO", "0")}:
                raise ValueError("mail_rewards requires a new database with inventory attachments")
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
                for sql in SCHEMA:
                    cur.execute(sql)
                cur.executemany(
                    "INSERT INTO gift_materials (id,category,icon,price,anitama,name,description) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s)", initial_rows())
                db.commit()
                cur.execute("SELECT table_name,engine FROM information_schema.tables WHERE table_schema=DATABASE()")
                tables = game_tables(cur.fetchall())
        if set(tables) == PLAYER_TABLES and set(tables.values()) == {"InnoDB"}:
            mysql_definitions.import_catalog(self)


class _Reader:
    def __init__(self, session, shared):
        self.session = session
        self.shared = shared

    def reader(self):
        # 首页传入的已是只读视图，嵌套读取沿用同一快照和锁级别。
        return self

    def execute(self, sql, args=()):
        query = MYSQL.get(getattr(sql, "name", None), sql)
        if not query.lstrip().upper().startswith("SELECT"):
            raise ValueError("expected SELECT")
        if self.shared:
            query += " FOR SHARE"
        return self.session._query(query, args)


class Session:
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
        if many:
            cur.executemany(query, [tuple(row[i] for i in indexes) for row in args])
        else:
            cur.execute(query, tuple(args[i] for i in indexes))
        return cur

    def executescript(self, sql):
        # DDL was provisioned before the service started. MySQL DDL commits implicitly.
        if not MYSQL.get(getattr(sql, "name", None), "").startswith("CREATE TABLE"):
            raise ValueError("unknown schema initialization")

    def executemany(self, sql, args):
        return self.execute(sql, args, many=True)

    def execute(self, sql, args=(), *, many=False):
        key = getattr(sql, "name", None)
        if key in _WRITES or key in _READS:
            self.write = key in _WRITES
            return
        if key and sql.startswith("CREATE TABLE"):
            return self.executescript(sql)
        query = MYSQL.get(key, sql)
        if (self.write and query.lstrip().upper().startswith("SELECT")
                # Missing public IDs must not gap-lock the next registration.
                and key not in {"delete_save_01", "gift_inventory_materials", "friend_public_id"}
                and not query.rstrip().upper().endswith("FOR UPDATE")):
            query += " FOR UPDATE"

        if key in ("create_save_01", "account_display_name_initialize"):
            user = args[0]
            if re.fullmatch(r"[1-9][0-9]{8}", user):
                self._query("INSERT IGNORE INTO mobage_accounts(user_id) VALUES (?)", (user,))
        try:
            return self._query(query, args, many=many)
        except pymysql.Error as exc:
            if key == "create_mobage_account" and exc.args[0] in (1062, 1264, 1467, 167):
                raise LookupError("Mobage user ID range exhausted") from None
            raise
