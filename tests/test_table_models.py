"""Check the MySQL schema and prepare the actual service statements without running them."""

from dataclasses import fields, is_dataclass
import tempfile
import unittest

from admin.records import SQL
from database import core, mysql_store, tables
from tests.fixtures import trace_sql
from tests.mysql_instance import instance, test_db


class TableModelTests(unittest.TestCase):
    def test_mysql_prepares_all_custom_queries_against_the_mapped_schema(self):
        with instance().template.lease() as connection, connection.cursor() as cur:
            for statements in (core._STATEMENTS, SQL):
                for name, statement in statements.items():
                    if statement.startswith("START TRANSACTION"):
                        continue
                    with self.subTest(name=name):
                        query, _ = mysql_store._bind(statement)
                        query = query.replace("%s", "?").replace("%%", "%")
                        cur.execute("PREPARE mapped_query FROM %s", (query,))
                        cur.execute("DEALLOCATE PREPARE mapped_query")

    def test_schema_verification_covers_types_nullable_defaults_and_keys(self):
        from database.mysql_store import Pool
        server = instance()
        with server.admin.cursor() as cur:
            cur.execute("CREATE DATABASE field_checks")
            pool = Pool(**server.options, database="field_checks")
            self.addCleanup(pool.close)
            tables.Row.metadata.create_all(pool.engine, checkfirst=False)
            cur.execute("INSERT INTO field_checks.story_edits SELECT * FROM pazuani_test.story_edits")
            cur.execute("ALTER TABLE field_checks.player_wallets MODIFY money INT NOT NULL")
            cur.execute("ALTER TABLE field_checks.character_models MODIFY costume_model_id BIGINT NOT NULL")
            cur.execute("ALTER TABLE field_checks.player_preferences ALTER awake_picture SET DEFAULT 1")
            cur.execute("ALTER TABLE field_checks.character_instances DROP PRIMARY KEY, "
                        "ADD PRIMARY KEY (user_id,serial_no,char_id)")
        with self.assertRaises(ValueError) as mismatch:
            pool.verify()
        for field in ("player_wallets.money", "character_models.costume_model_id",
                      "player_preferences.awake_picture", "character_instances"):
            self.assertIn(field, str(mismatch.exception))

    def test_sync_batches_composite_keys_and_rolls_back_with_the_caller(self):
        with tempfile.TemporaryDirectory() as folder:
            path = test_db(folder)
            model = tables.ActivityProgress
            user = "A' ?%s"
            with core._write_transaction(path) as db:
                statements = []
                with trace_sql(db, statements):
                    db.sync(*(model(user, str(index), index) for index in range(100)))
                self.assertEqual(len(statements), 1)
                self.assertNotIn(user, statements[0])
                db.sync(model(user, "3", 17), model("other", "3", 8))
                self.assertEqual(db.get(model, user_id=user, metric="3").value, 17)
                self.assertEqual(len(list(db.find(model, user_id=user))), 100)
            with self.assertRaisesRegex(ValueError, "cancel"), core._write_transaction(path) as db:
                db.remove(model, user_id=user)
                raise ValueError("cancel")
            with core.connect(path) as db:
                self.assertEqual(db.get(model, user_id=user, metric="3").value, 17)
                self.assertEqual(db.get(model, user_id="other", metric="3").value, 8)

    def test_every_game_table_has_a_row_class(self):
        self.assertEqual(set(tables.MODELS), mysql_store.TABLES)
        for name, model in tables.MODELS.items():
            self.assertTrue(is_dataclass(model))
            self.assertEqual(model.__tablename__, name)
            self.assertEqual(model.columns(), tuple(f.name for f in fields(model)))
        instance().template.verify()
