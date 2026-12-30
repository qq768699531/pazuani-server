import tempfile
import unittest

from pymysql import IntegrityError
from tests.mysql_instance import test_db as isolated
from database import chara_boost
from game.character_boost import STAGES
from game import login_rewards
from tools.directus_operations import KEYS, migrate, needs_migration


class OperationKeys(unittest.TestCase):
    def test_migrate_populated_tables_and_preserve_record_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = isolated(tmp)
            with db.mysql.lease() as conn, conn.cursor() as c:
                for table, fields in KEYS.items():
                    self.assertFalse(needs_migration(c, table))
                    c.execute(f"""ALTER TABLE {table} DROP COLUMN id, DROP INDEX uq_{table},
                                ADD PRIMARY KEY ({','.join(fields)})""")
                samples = {
                    "chara_boost": "(1,10,20,2.0,1,0,0,0)",
                    "login_rewards": "('2028-02',1,'money',1,'a')",
                }
                for table, values in samples.items():
                    c.execute(f"INSERT INTO {table} VALUES {values}")
                    migrate(c, table)
                    migrate(c, table)
                    self.assertFalse(needs_migration(c, table))
                    c.execute(f"SELECT * FROM {table}")
                    row = c.fetchone()
                    self.assertGreater(row[0], 0)
                    self.assertEqual(row[1], 1 if table == "chara_boost" else "2028-02")
                    with self.assertRaises(IntegrityError):
                        c.execute(f"INSERT INTO {table} VALUES (NULL,{values[1:]}")
                    c.execute(f"DELETE FROM {table}")
                conn.commit()
            boost = dict(chara_id=1, start_date=1, end_date=5, atk_rate=2,
                         **{key: True for key in STAGES})
            version = chara_boost.read(db)[1]
            month_version = ""
            ids = []
            for value in (2, 3):
                _, version = chara_boost.save(db, [dict(boost, atk_rate=value)], version)
                month_version = login_rewards.save(db, "2028-02", [dict(kind="money", amount=value)]*29,
                                                   month_version)["revision"]
                with db.mysql.lease() as conn, conn.cursor() as c:
                    c.execute("SELECT id FROM chara_boost")
                    boost_id = c.fetchone()
                    c.execute("SELECT id FROM login_rewards ORDER BY ordinal")
                    ids.append((boost_id, c.fetchall()))
            self.assertEqual(ids[0], ids[1])
            chara_boost.save(db, [], version)
            self.assertEqual(chara_boost.read(db)[0], [])
