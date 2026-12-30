"""Disposable MySQL 8 process for server tests. Never reads deployment credentials."""
import atexit
from functools import lru_cache
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time

import pymysql

from database.mysql_store import TABLES
from database.paths import MySQLDatabase
from tools import initial_data, mysql_definitions
from tools.research_db import ResearchPool


class Instance:
    def __init__(self, *, binlog=False):
        exe = os.environ.get("PAZUANI_TEST_MYSQLD") or shutil.which("mysqld")
        if not exe:
            raise RuntimeError("Set PAZUANI_TEST_MYSQLD to a MySQL 8 mysqld executable")
        self.temp = tempfile.TemporaryDirectory(prefix="pazuani-test-")
        self.slots = []
        self.writes = {}
        self.lock = threading.Lock()
        self.process = None
        atexit.register(self.close)
        base = Path(self.temp.name)
        cmd = [exe, "--no-defaults", "--datadir=" + str(base / "data")]
        subprocess.run(cmd + ["--initialize-insecure", "--console"], check=True,
                       stdout=subprocess.DEVNULL, timeout=90)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        password = secrets.token_hex(24)
        self.options = dict(host="127.0.0.1", port=port, user="root", password=password)
        init = base / "init.sql"
        init.write_text(f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{password}';\n"
                        "CREATE DATABASE pazuani_test;\n", encoding="ascii")
        self.process = subprocess.Popen(cmd + ["--bind-address=127.0.0.1", f"--port={port}",
            "--mysqlx=OFF", "--log-bin=mysql-bin" if binlog else "--skip-log-bin",
            "--innodb-flush-log-at-trx-commit=2",
            "--init-file=" + str(init), "--console"], stdout=subprocess.DEVNULL)
        for _ in range(300):
            if self.process.poll() is not None:
                raise RuntimeError("test MySQL exited")
            try:
                self.admin = pymysql.connect(**self.options, database="pazuani_test", autocommit=True)
                break
            except pymysql.OperationalError:
                time.sleep(0.1)
        else:
            raise TimeoutError("test MySQL did not start")
        init.unlink()
        self.template = ResearchPool(**self.options, database="pazuani_test")
        mysql_definitions.initialize_schema(self.template)
        # 单项测试显式指定参测名单，模板中的卡池保持关闭。
        with self.template.connection() as db, db:
            initial_data.prepare(db)

    def close(self):
        for _, pool in self.slots:
            pool.close()
        if hasattr(self, "template"):
            self.template.close()
        if self.process and self.process.poll() is None:
            try:
                with self.admin.cursor() as cur:
                    cur.execute("SHUTDOWN")
                self.process.wait(timeout=12)
            except (AttributeError, pymysql.Error, subprocess.TimeoutExpired):
                self.process.terminate()
                self.process.wait()
        if hasattr(self, "admin"):
            self.admin.close()
        self.temp.cleanup()

    def database(self, directory):
        directory = Path(directory).resolve()
        directory.mkdir(parents=True, exist_ok=True)
        with self.lock, self.admin.cursor() as cur:
            for i, (old, pool) in enumerate(self.slots):
                if old == directory:
                    return MySQLDatabase(pool, directory, directory)
            for i, (old, pool) in enumerate(self.slots):
                if not old.exists():
                    break
            else:
                i = len(self.slots)
                name = f"isolated_{i}"
                cur.execute(f"CREATE DATABASE {name}")
                for table in sorted(TABLES):
                    cur.execute(f"CREATE TABLE {name}.`{table}` LIKE pazuani_test.`{table}`")
                pool = ResearchPool(**self.options, database=name)
                self.slots.append((directory, pool))
            name = pool.database

            # Restore only tables written by the previous test. Absent counters require a reset.
            def writes():
                cur.execute("SELECT OBJECT_NAME, COUNT_WRITE FROM performance_schema.table_io_waits_summary_by_table "
                            "WHERE OBJECT_SCHEMA=%s", (name,))
                return dict(cur.fetchall())

            counters = writes()
            previous = self.writes.get(name, {})
            cur.execute("SELECT table_name FROM information_schema.columns "
                        "WHERE table_schema=%s AND extra LIKE '%%auto_increment%%'", (name,))
            auto = {row[0] for row in cur}
            for table in sorted(TABLES):
                if table in counters and previous.get(table) == counters[table]:
                    continue
                target = f"{name}.`{table}`"
                if table in auto and previous:
                    cur.execute(f"TRUNCATE TABLE {target}")
                elif previous:
                    cur.execute(f"DELETE FROM {target}")
                # CREATE LIKE and TRUNCATE reset the game's initial counter.
                if table == "mobage_accounts":
                    cur.execute(f"ALTER TABLE {target} AUTO_INCREMENT=100000000")
                cur.execute(f"INSERT INTO {target} SELECT * FROM pazuani_test.`{table}`")
            self.writes[name] = writes()
            self.slots[i] = (directory, pool)
            return MySQLDatabase(pool, directory, directory)


@lru_cache(maxsize=1)
def instance():
    return Instance()


def test_db(directory):
    return instance().database(directory)


test_db.__test__ = False


def seed_db():
    server = instance()
    root = Path(server.temp.name)
    return MySQLDatabase(server.template, root, root)
