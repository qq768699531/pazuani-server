"""MySQL 8 player and definition store with shared transactions."""
from contextlib import contextmanager
from functools import lru_cache
import json
from queue import Empty, Full, LifoQueue
import re
import sqlite3
import threading

import pymysql
from pymysql.constants import CLIENT

from . import core, definitions, mysql_definitions

MYSQL = core._load_statements("mysql_statements.sql")
SCHEMA = [part.strip() for sql in MYSQL.values() if sql.startswith("CREATE TABLE")
          for part in sql.split(";") if part.strip()]
PLAYER_TABLES = {sql.split()[5] for sql in SCHEMA}
TABLES = PLAYER_TABLES | mysql_definitions.TABLES
NAMES = {sql: key for key, sql in core._STATEMENTS.items()}
NAMES[definitions._SQL["upsert_story_character"]] = "upsert_story_character"
for name, statement in core._load_statements("admin_statements.sql").items():
    if name in MYSQL:
        NAMES[statement] = name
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
    def connection(self):
        with self.lease() as db:
            yield Session(db)

    def ensure_runtime_tables(self):
        with self.lease() as db, db.cursor() as cur:
            self._check_instance(cur)
            cur.execute("SELECT table_name,engine FROM information_schema.tables WHERE table_schema=DATABASE()")
            tables = dict(cur.fetchall())
            missing = TABLES - set(tables)
            provisionable = {"account_deletions", "chara_boost", "chara_boost_revision", "login_rewards",
                       "gift_campaigns", "gift_rewards", "gift_revision", "gift_materials"}
            if (missing and missing <= provisionable and set(tables) <= TABLES
                    and set(tables.values()) == {"InnoDB"}):
                for table in sorted(missing):
                    cur.execute(MYSQL["initialize_" + table])
                db.commit()

    def verify(self, *, initialize=False, source=definitions.DEFAULT_PATH):
        if initialize:
            self._initialize(source)
        with self.lease() as db, db.cursor() as cur:
            self._check_instance(cur)
            cur.execute("SELECT table_name,engine FROM information_schema.tables WHERE table_schema=DATABASE()")
            tables = dict(cur.fetchall())
            if set(tables) != TABLES or any(v != "InnoDB" for v in tables.values()):
                raise ValueError("unexpected or incomplete MySQL schema")
            cur.execute("SELECT 1 FROM story_edits WHERE id=1")
            if not cur.fetchone():
                raise ValueError("missing story settings")

    def _check_instance(self, cur):
        cur.execute("SELECT DATABASE(), VERSION()")
        name, version = cur.fetchone()
        if name != self.database or not version.startswith("8."):
            raise ValueError("unexpected MySQL instance")

    def _initialize(self, source):
        if self.database not in (PRIMARY, "pazuani_test"):
            raise ValueError("unexpected initialization target")
        with self.lease() as db, db.cursor() as cur:
            self._check_instance(cur)
            cur.execute("SELECT table_name,engine FROM information_schema.tables WHERE table_schema=DATABASE()")
            tables = dict(cur.fetchall())
            if not tables:
                for sql in SCHEMA:
                    cur.execute(sql)
                db.commit()
                cur.execute("SELECT table_name,engine FROM information_schema.tables WHERE table_schema=DATABASE()")
                tables = dict(cur.fetchall())
        if set(tables) == PLAYER_TABLES and set(tables.values()) == {"InnoDB"}:
            mysql_definitions.import_catalog(self, source)


class Session:
    mysql = True
    statements = MYSQL

    def __init__(self, db):
        self.db = db
        self.write = False

    def __enter__(self):
        return self

    def __exit__(self, kind, error, trace):
        if kind is None:
            self.commit()
        else:
            self.rollback()

    def commit(self):
        self.db.commit()
        self.write = False

    def rollback(self):
        self.db.rollback()
        self.write = False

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
            return
        if key in ("register_save_account", "register_named_account", "register_mobage_accounts"):
            return
        if sql.startswith("CREATE TABLE"):
            return self.executescript(sql)
        query = MYSQL.get(key, sql)
        if self.write and query.startswith("SELECT") and key != "delete_save_01":
            query += " FOR UPDATE"

        if key == "mobage_device" and self.write:
            # Lock this device before allocating a number, including its first login.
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
