import json
import tempfile
from pathlib import Path
from unittest import TestCase, mock

import pymysql

from tests.mysql_instance import Instance, close_shared
from tools import mysql_mirror as mirror


class MirrorTests(TestCase):
    def setUp(self):
        close_shared()

    def test_rebaseline_requires_matching_quiescent_databases_and_a_promoted_source(self):
        server = Instance(binlog=True)
        self.addCleanup(server.close)
        with server.admin.cursor() as c:
            c.execute("CREATE DATABASE baseline_source")
            c.execute("CREATE DATABASE baseline_target")
            c.execute("CREATE TABLE baseline_target.cards (id INT PRIMARY KEY)")
            c.execute("INSERT INTO baseline_target.cards VALUES (1)")

        def cloud():
            return pymysql.connect(**server.options, database="baseline_target",
                                   client_flag=mirror.CLIENT.MULTI_STATEMENTS)

        with tempfile.TemporaryDirectory() as directory, pymysql.connect(
                **server.options, database="baseline_source",
                client_flag=mirror.CLIENT.MULTI_STATEMENTS) as db, server.admin.cursor() as c:
            state = Path(directory) / "state.json"

            def rejected(reason, target=cloud):
                before = state.read_bytes()
                with self.assertRaisesRegex(RuntimeError, reason):
                    mirror.rebaseline(db, target, state)
                self.assertEqual(state.read_bytes(), before)

            with self.assertRaises(FileNotFoundError):
                mirror.rebaseline(db, cloud, state)
            self.assertFalse(state.exists())
            with cloud() as remote:
                mirror.clone(db, remote, state)
                rejected("staging")
                remote.rollback()
                mirror.finalize(db, remote, state)
            promoted = json.loads(state.read_text())
            mirror.save(state, dict(promoted, pending={}))
            rejected("pending")
            mirror.save(state, dict(promoted, position=["other", *promoted["position"][1:]]))
            rejected("local server changed")
            mirror.save(state, promoted)
            c.execute("ALTER TABLE baseline_source.cards ADD COLUMN model INT")
            rejected("schema")
            c.execute("ALTER TABLE baseline_target.cards ADD COLUMN model INT")
            c.execute("UPDATE baseline_target.cards SET model=7")
            rejected("replica mismatch")
            c.execute("UPDATE baseline_source.cards SET model=7")

            def concurrent_write():
                c.execute("INSERT INTO baseline_source.cards VALUES (2,8)")
                return cloud()

            rejected("position", concurrent_write)
            c.execute("DELETE FROM baseline_source.cards WHERE id=2")
            with self.assertRaisesRegex(RuntimeError, "local schema drift"):
                mirror.sync(db, cloud, state, "sync")
            self.assertEqual(json.loads(state.read_text()), promoted)
            mirror.rebaseline(db, cloud, state)
            mirror.sync(db, cloud, state, "verify")
            mirror.sync(db, mock.Mock(side_effect=AssertionError), state, "sync")
            c.execute("UPDATE baseline_source.cards SET model=9")
            mirror.sync(db, cloud, state, "sync")
            mirror.sync(db, cloud, state, "verify")
            c.execute("DROP TABLE baseline_source.cards")
            c.execute("DROP TABLE baseline_target.cards")
            rejected("empty")

    def test_snapshot_retry_and_recovery(self):
        server = Instance(binlog=True)
        self.addCleanup(server.close)
        with server.admin.cursor() as c:
            c.execute("CREATE DATABASE mirror_source")
            c.execute("CREATE DATABASE mirror_target")
            c.execute("CREATE TABLE mirror_target.items (id INT PRIMARY KEY, body JSON,"
                      " model INT GENERATED ALWAYS AS (id+1) VIRTUAL)")
            c.execute("CREATE TABLE mirror_target.parts (id INT, seq INT, label TEXT,"
                      "PRIMARY KEY(id, seq), FOREIGN KEY(id) REFERENCES items(id) ON DELETE CASCADE)")
            c.execute("INSERT INTO mirror_target.items(id,body) VALUES (1,JSON_ARRAY(1)),(2,NULL)")
            c.execute("INSERT INTO mirror_target.parts VALUES (1,1,'x'),(2,1,'y')")

        def cloud():
            return pymysql.connect(**server.options, database="mirror_target",
                                   client_flag=mirror.CLIENT.MULTI_STATEMENTS)

        with tempfile.TemporaryDirectory() as directory, pymysql.connect(
                **server.options, database="mirror_source",
                client_flag=mirror.CLIENT.MULTI_STATEMENTS) as db:
            state = Path(directory) / "state.json"
            with cloud() as remote:
                mirror.clone(db, remote, state)
                with self.assertRaises(RuntimeError):
                    mirror.clone(db, remote, state)
                with self.assertRaises(RuntimeError):
                    mirror.sync(db, cloud, state, "sync")
                remote.rollback()
                mirror.finalize(db, remote, state)
                with self.assertRaises(RuntimeError):
                    mirror.finalize(db, remote, state)
            offline = mock.Mock(side_effect=ConnectionError)
            mirror.sync(db, offline, state, "sync")
            offline.assert_not_called()
            with db.cursor() as c:
                c.execute("DELETE FROM items WHERE id=1")
                c.execute("UPDATE parts SET label='new' WHERE id=2")
                c.execute("INSERT INTO items(id,body) VALUES (3,JSON_ARRAY(2))")
            db.commit()
            checkpoint = state.read_bytes()
            with self.assertRaises(ConnectionError):
                mirror.sync(db, offline, state, "sync")
            self.assertEqual(state.read_bytes(), checkpoint)
            save = mirror.save

            def crash_after_commit(path, value):
                if "pending" not in value:
                    raise OSError("interrupted")
                save(path, value)

            with mock.patch.object(mirror, "save", crash_after_commit), self.assertRaises(OSError):
                mirror.sync(db, cloud, state, "sync")
            with db.cursor() as c:
                c.execute("INSERT INTO parts VALUES (3,1,'z')")
            db.commit()
            mirror.sync(db, cloud, state, "sync")
            mirror.sync(db, cloud, state, "verify")
            with cloud() as remote, remote.cursor() as c:
                c.execute("SELECT * FROM parts ORDER BY id")
                self.assertEqual(c.fetchall(), ((2, 1, "new"), (3, 1, "z")))
                c.execute("DELETE FROM parts")
                remote.commit()
            with db.cursor() as c:
                c.execute("DELETE FROM parts WHERE id=3")
            db.commit()
            with self.assertRaisesRegex(RuntimeError, "unexpected cloud change"):
                mirror.sync(db, cloud, state, "sync")
