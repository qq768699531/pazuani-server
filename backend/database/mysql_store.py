"""MySQL 8 player store. Definitions stay in a separate SQLite connection."""
from contextlib import closing, contextmanager
from functools import lru_cache
import json
from queue import Empty, Full, LifoQueue
import re
import sqlite3
import threading

import pymysql
from pymysql.constants import CLIENT

from . import core, definitions

MYSQL = core._load_statements("mysql_statements.sql")
SCHEMA = [part.strip() for sql in MYSQL.values() if sql.startswith("CREATE TABLE")
          for part in sql.split(";") if part.strip()]
TABLES = {sql.split()[5] for sql in SCHEMA}
NAMES = {sql: key for key, sql in core._STATEMENTS.items()}
DEFINITION_TABLES = definitions._REQUIRED_TABLES | {"monster_definitions", "resource_only_characters"}
PRIMARY = "pazuani"
BACKUP = "pazuani-backup"


@lru_cache(maxsize=1024)
def _bind(sql):
    """Translate SQLite numbered and anonymous parameters, never their values."""
    indexes = []
    def marker(match):
        index = int(match[1]) - 1 if match[1] else max(indexes, default=-1) + 1
        indexes.append(index)
        return "%s"
    query = re.sub(r"\?(\d*)", marker, sql.replace("%", "%%"))
    return query, indexes


@lru_cache(maxsize=1024)
def _definition_sql(sql):
    tables = set(re.findall(r"\b(?:FROM|JOIN|UPDATE|INTO)\s+(\w+)", sql, re.I))
    if tables & DEFINITION_TABLES and tables & TABLES:
        raise ValueError("cross-store query")
    return bool(tables & DEFINITION_TABLES)


class Pool:
    """Bound concurrent leases. Discard broken connections without replaying writes."""
    def __init__(self, *, host, port, database, user, password, ca=None, limit=10):
        if not password or not 1 <= limit <= 10:
            raise ValueError("invalid MySQL settings")
        options = {}
        if host != "127.0.0.1":
            if not ca:
                raise ValueError("RDS CA required")
            options.update(ssl_ca=str(ca), ssl_verify_cert=True, ssl_verify_identity=True)
        self.database = database
        self._options = dict(host=host, port=port, user=user, password=password,
                             database=database, charset="utf8mb4", autocommit=False,
                             connect_timeout=6, read_timeout=20, write_timeout=20,
                             client_flag=CLIENT.FOUND_ROWS, **options)
        self._idle = LifoQueue(maxsize=min(5, limit))
        self._slots = threading.BoundedSemaphore(limit)

    @classmethod
    def from_runtime(cls, runtime):
        private = runtime / "private"
        config = json.loads((private / "mysql.json").read_text(encoding="utf-8-sig"))
        host = config["host"]
        if not re.fullmatch(r"[a-z0-9-]+\.mysql\.rds\.aliyuncs\.com", host):
            raise ValueError("invalid RDS hostname")
        password = (private / "mysql-password.txt").read_text(encoding="utf-8-sig").rstrip("\r\n")
        ca = private / "ApsaraDB-CA-Chain.pem"
        if not ca.is_file():
            raise FileNotFoundError(ca)
        return cls(host=host, port=config.get("port", 3306), user=config["user"], database=PRIMARY, password=password, ca=ca)

    @contextmanager
    def lease(self):
        if not self._slots.acquire(timeout=10):
            raise sqlite3.OperationalError("MySQL pool busy")
        db = None
        try:
            try:
                db = self._idle.get_nowait()
                db.ping(reconnect=False)
            except (Empty, pymysql.Error):
                if db and db.open:
                    db.close()
                db = pymysql.connect(**self._options)
            yield db
            # A SELECT can leave a repeatable-read snapshot even if the last
            # status packet did not report a transaction.
            db.rollback()
            try:
                self._idle.put_nowait(db)
                db = None
            except Full:
                pass
        except pymysql.Error as exc:
            category = sqlite3.IntegrityError if isinstance(exc, pymysql.IntegrityError) else sqlite3.OperationalError
            raise category(f"MySQL error {exc.args[0]}") from None
        finally:
            self._slots.release()
            if db and db.open:
                db.close()

    def close(self):
        while True:
            try:
                self._idle.get_nowait().close()
            except Empty:
                break

    @contextmanager
    def connection(self, path):
        with self.lease() as db, closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True,
                                                       timeout=10)) as catalog:
            yield Session(db, catalog)

    def verify(self, *, initialize=False):
        with self.lease() as db, db.cursor() as cur:
            cur.execute("SELECT DATABASE(), VERSION()")
            name, version = cur.fetchone()
            if name != self.database or not version.startswith("8."):
                raise ValueError("unexpected MySQL instance")
            cur.execute("SELECT table_name,engine FROM information_schema.tables WHERE table_schema=DATABASE()")
            tables = dict(cur.fetchall())
            if initialize and not tables:
                if self.database not in (PRIMARY, "pazuani_test"):
                    raise ValueError("unexpected initialization target")
                for sql in SCHEMA:
                    cur.execute(sql)
                db.commit()
                cur.execute("SELECT table_name,engine FROM information_schema.tables WHERE table_schema=DATABASE()")
                tables = dict(cur.fetchall())
            if set(tables) != TABLES or any(v != "InnoDB" for v in tables.values()):
                raise ValueError("unexpected or incomplete MySQL schema")


class Session:
    def __init__(self, db, catalog):
        self.db = db
        self.catalog = catalog
        self.write = False
        self.writer = None

    def __enter__(self):
        return self

    def __exit__(self, kind, error, trace):
        if kind is None:
            self.commit()
        else:
            self.rollback()

    def commit(self):
        self.db.commit()
        self.catalog.commit()
        self.write = False
        self.writer = None

    def rollback(self):
        self.db.rollback()
        self.catalog.rollback()
        self.write = False
        self.writer = None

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
        if not MYSQL.get(NAMES.get(sql), "").startswith("CREATE TABLE"):
            raise ValueError("unknown schema initialization")

    def executemany(self, sql, args):
        return self.execute(sql, args, many=True)

    def execute(self, sql, args=(), *, many=False):
        key = NAMES.get(sql)
        if sql in ("BEGIN", "BEGIN IMMEDIATE"):
            self.write = sql == "BEGIN IMMEDIATE"
            self.catalog.execute("BEGIN")
            return
        if key in ("register_save_account", "register_named_account", "register_mobage_accounts"):
            return
        if sql.startswith("CREATE TABLE"):
            return self.executescript(sql)
        if key == "seed_friend_config":
            args = self.catalog.execute(sql[sql.index("SELECT"):]).fetchone()[2:]
        elif _definition_sql(sql):
            if not sql.startswith("SELECT"):
                self._mark_writer("definitions")
            method = self.catalog.executemany if many else self.catalog.execute
            return method(sql, args)

        query = MYSQL.get(key, sql)
        if query.startswith(("INSERT", "UPDATE", "DELETE")):
            self._mark_writer("users")
        elif self.write and query.startswith("SELECT") and key != "delete_save_01":
            query += " FOR UPDATE"

        if key == "mobage_device" and self.write:
            # Lock this device before allocating a number, including its first login.
            self._mark_writer("users")
            self._query("INSERT INTO mobage_devices (device_id,user_id) VALUES (?, '') "
                        "ON DUPLICATE KEY UPDATE device_id=device_id", args)
            query = "SELECT user_id,session_id FROM mobage_devices WHERE device_id=? AND user_id<>'' FOR UPDATE"
        if key in ("create_save_01", "account_display_name_initialize"):
            user = args[0]
            if re.fullmatch(r"[1-9][0-9]{0,9}", user) and int(user) <= 2147483647:
                self._query("INSERT IGNORE INTO mobage_accounts(user_id) VALUES (?)", (user,))
        if key == "consume_recovery_item":
            result = self._query(query, args)
            if result.rowcount:
                return self._query("SELECT use_item_id FROM player_items WHERE user_id=? AND item_id=?", args[1:])
            return self._query("SELECT 1 WHERE FALSE")
        if key == "activity_grant":
            row = self._query("SELECT num,use_item_id FROM player_items WHERE user_id=? AND item_id=? FOR UPDATE",
                              args[:2]).fetchone()
            if row and (row[1] != args[3] or row[0] + args[2] > 2147483647):
                raise LookupError("incompatible item or quantity")
        try:
            return self._query(query, args, many=many)
        except pymysql.Error as exc:
            if key == "create_mobage_account" and exc.args[0] in (1062, 1264, 1467, 167):
                raise LookupError("Mobage user ID range exhausted") from None
            raise

    def _mark_writer(self, target):
        if self.writer and self.writer != target:
            raise ValueError("mixed writes across databases")
        self.writer = target
