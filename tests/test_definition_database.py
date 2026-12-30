import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import definition_fixtures, inventory_fixtures, mail_fixtures, player_fixtures
from tests.fixtures import replace_catalog
from database.core import StorageConflict, connect
from tests.mysql_instance import seed_db, test_db
from game import character_definitions
from game import character_inventory
import database
import database.core
import database.gacha
import database.mail
from database import definitions as definition_database
from game import gacha
from game import mail
from game import tutorial_catalog
from game import wallet
from . import fixtures


class DefinitionDatabaseTests(unittest.TestCase):
    def test_game_rules_installation_preserves_the_rest_of_the_schema(self):
        from tools.mysql_definitions import CHARACTER_RULES, GAME_RULES
        from database.mysql_store import Pool, TABLES
        from tests.mysql_instance import instance
        from tools import publish_remote, rds

        missing = CHARACTER_RULES | GAME_RULES
        server = instance()
        with server.admin.cursor() as cur:
            cur.execute("CREATE DATABASE rule_test")
            for name in sorted(TABLES - missing):
                cur.execute(f"CREATE TABLE rule_test.{name} LIKE pazuani_test.{name}")
            cur.execute("INSERT INTO rule_test.story_actors SELECT * FROM pazuani_test.story_actors")
            cur.execute("INSERT INTO rule_test.story_edits SELECT * FROM pazuani_test.story_edits")
            cur.execute("INSERT INTO rule_test.characters VALUES (1, 'Edited', 3, 1)")

        pool = Pool(**server.options, database="rule_test")
        self.addCleanup(pool.close)
        rds.install_game_rules(pool)
        with self.assertRaises(ValueError):
            rds.install_game_rules(pool)
        with pool.lease() as conn, conn.cursor() as cur:
            cur.execute("SELECT name FROM characters WHERE id=1")
            self.assertEqual(cur.fetchone(), ("Edited",))
            for name in missing:
                cur.execute(f"SELECT * FROM {name}")
                rows = cur.fetchall()
                cur.execute(f"SELECT * FROM pazuani_test.{name}")
                self.assertCountEqual(rows, cur.fetchall())

            def query(command, timeout):
                cur.execute(command[-1])
                return str(cur.fetchone()[0]).encode()

            with mock.patch.object(publish_remote.subprocess, "check_output", side_effect=query):
                publish_remote.check_game_rules()
                cur.execute("DELETE FROM normal_campaign")
                with self.assertRaisesRegex(RuntimeError, "game rules"):
                    publish_remote.check_game_rules()

    def test_install_game_rules_after_character_tables(self):
        from tools.mysql_definitions import GAME_RULES
        from database.mysql_store import Pool, TABLES
        from tests.mysql_instance import instance
        from tools import rds

        server = instance()
        with server.admin.cursor() as cur:
            cur.execute("CREATE DATABASE campaign_test")
            for name in sorted(TABLES - GAME_RULES):
                cur.execute(f"CREATE TABLE campaign_test.{name} LIKE pazuani_test.{name}")
            cur.execute("INSERT INTO campaign_test.story_edits SELECT * FROM pazuani_test.story_edits")
            cur.execute("INSERT INTO campaign_test.character_appearances VALUES (1, 12)")
        pool = Pool(**server.options, database="campaign_test")
        self.addCleanup(pool.close)
        rds.install_game_rules(pool)
        with pool.lease() as db, db.cursor() as cur:
            cur.execute("SELECT * FROM character_appearances")
            self.assertEqual(cur.fetchall(), ((1, 12),))
            cur.execute("SELECT COUNT(*) FROM normal_campaign")
            self.assertEqual(cur.fetchone(), (137,))

    def test_failed_rule_import_rolls_back_all_rows_and_fails_verification(self):
        from sqlalchemy import func, select
        from sqlalchemy.exc import IntegrityError

        from database import tables
        from tools import mysql_definitions
        from database.mysql_store import Pool, TABLES
        from tests.mysql_instance import instance

        server = instance()
        rules = mysql_definitions.GAME_RULES
        with server.admin.cursor() as cur:
            cur.execute("CREATE DATABASE failed_rules")
        pool = Pool(**server.options, database="failed_rules")
        self.addCleanup(pool.close)
        tables.Row.metadata.create_all(pool.engine, tables=[tables.MODELS[k].__table__ for k in TABLES - rules])
        seed = mysql_definitions.seed_data()
        with pool.connection() as db, db:
            db.add(tables.StoryEdits(*seed["story_edits"]["rows"][0]))
        rows = seed["normal_campaign"]["rows"]
        rows.append(rows[0])
        with mock.patch.object(mysql_definitions, "seed_data", return_value=seed), self.assertRaises(IntegrityError):
            mysql_definitions.import_game_rules(pool, rules)
        with pool.connection() as db:
            for name in rules:
                self.assertEqual(db.execute(select(func.count()).select_from(tables.MODELS[name])).fetchone(), (0,))
        with self.assertRaisesRegex(ValueError, "missing game rules"):
            pool.verify()

    def test_initial_data_is_atomic_and_respects_admin_changes(self):
        from database import tables
        from tools import initial_data

        db = test_db(self.enterContext(tempfile.TemporaryDirectory()))
        with connect(db) as session, session:
            for table in (tables.DrawRosters, tables.DrawPoolConfig, tables.ItemMaster,
                          tables.CharaBoostRevision, tables.GiftRevision):
                session.replace_all(table, [])
        with mock.patch.object(initial_data, "seed_guide_pools", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                initial_data.initialize(db.mysql)
        with connect(db) as session:
            self.assertFalse(session.exists(tables.DrawRosters, kind="friend"))
            self.assertFalse(session.exists(tables.ItemMaster, item_id=22))

        initial_data.initialize(db.mysql)
        with connect(db) as session, session:
            self.assertTrue(session.get(tables.DrawPoolConfig, kind="friend").enabled)
            self.assertTrue(session.exists(tables.CharaBoostRevision, id=1))
            self.assertTrue(session.exists(tables.GiftRevision, id=1))
            session.change(tables.ItemMaster, dict(name="Edited"), item_id=22)
            session.remove(tables.DrawPoolConfig, kind="friend")
        initial_data.initialize(db.mysql)
        with connect(db) as session:
            self.assertEqual(session.get(tables.ItemMaster, item_id=22).name, "Edited")
            self.assertFalse(session.exists(tables.DrawPoolConfig, kind="friend"))

    def test_initialized_database_needs_no_seed_for_verification_or_game_reads(self):
        from tools import mysql_definitions

        db = seed_db()
        with mock.patch.object(mysql_definitions, "seed_data", side_effect=AssertionError("unexpected import")):
            mysql_definitions.initialize(db.mysql)
            self.assertTrue(character_definitions.load(db))

    def test_repeated_initialization_preserves_edits(self):
        from tools.mysql_definitions import import_catalog
        with tempfile.TemporaryDirectory() as directory:
            db = test_db(directory)
            with connect(db) as session, session:
                session.execute("UPDATE characters SET name='Edited' WHERE id=1")
            with self.assertRaisesRegex(ValueError, "existing definitions"):
                import_catalog(db.mysql)
            with connect(db) as session:
                self.assertEqual(session.execute("SELECT name FROM characters WHERE id=1").fetchone(), ("Edited",))

    def test_story_definition_edits_persist_without_entering_character_catalog(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            path.mysql.verify()
            story = character_definitions.load_story_character(path)[32000]
            story["name"] = "Edited story character"
            definition_fixtures.save_story_character(path, story)
            path.mysql.verify()
            self.assertEqual(character_definitions.load_story_character(path)[32000], story)
            self.assertNotIn(32000, character_definitions.load(path))
            with self.assertRaisesRegex(ValueError, "invalid story character definition"):
                definition_fixtures.save_story_character(path, {**story, "model_id": 2147483647})
            self.assertEqual(character_definitions.load_story_character(path)[32000], story)

    def test_tutorial_edits_survive_initialization_and_invalid_edits_do_not_apply(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            path.mysql.verify()
            catalog = character_definitions.load(path)
            rows = definition_database.read_tutorials(path)
            rows[0]["character_id"] = 2
            definition_fixtures.save_tutorials(path, rows, catalog)
            path.mysql.verify()
            self.assertEqual(tutorial_catalog.load(path, catalog)[0]["character_id"], 2)
            rows[0]["character_id"] = 2147483647
            with self.assertRaises(ValueError):
                definition_fixtures.save_tutorials(path, rows, catalog)
            self.assertEqual(tutorial_catalog.load(path, catalog)[0]["character_id"], 2)

    def test_assignment_batch_rolls_back_on_invalid_character(self):
        records, indexes = definition_fixtures.read(seed_db())
        special = next(row for row in records[2] if row["kind"] == "special")
        effect = next(row for row in records[3] if row["kind"] == "special")
        records[2].append({**special, "id": 3, "effect_id": 3})
        records[3].append({**effect, "id": 3})
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            replace_catalog(path, records, indexes)
            with self.assertRaisesRegex(ValueError, "unknown character_id"):
                definition_fixtures.assign_specials(path, [(1, 3), (2147483647, 3)])
            current, _ = definition_fixtures.read(path)
            original_id = records[1][0]["skill_ids"]["em_spat"]
            other_id = records[1][1]["skill_ids"]["em_spat"]
            self.assertEqual(current[1][0]["skill_ids"]["em_spat"], original_id)
            definition_fixtures.assign_specials(path, [(1, 3)])
            current, _ = definition_fixtures.read(path)
            self.assertEqual(current[1][0]["skill_ids"]["em_spat"], 3)
            self.assertEqual(current[1][1]["skill_ids"]["em_spat"], other_id)

    def test_local_loadout_generation_preserves_explicit_choices_and_is_idempotent(self):
        records, indexes = definition_fixtures.read(seed_db())
        parameters = {row["id"]: row for row in records[1]}
        parameters[1]["skill_ids"]["em_spat"] = 1
        parameters[1]["special_override"] = {"em_spattribute": 8, "em_spaticonid": 29}
        parameters[1]["skill_ids"]["em_cnat3"] = 2
        parameters[2]["skill_ids"]["em_spat"] = 1
        parameters[2]["special_override"] = {"em_geo": 7, "em_spateffectid": 33}
        special_effect = {"id": 1, "kind": "special",
                          "param": {"em_geo": 100, "em_spattribute": 0,
                                    "em_spaticonid": 0, "em_spateffectid": 0}}
        skill_effect = {"id": 2, "kind": "skill", "param": next(
            row["param"] for row in records[3] if row["kind"] == "skill").copy()}
        skill_effect["param"]["em_cnattypeid"] = 0
        records[2].extend([
            {"id": 1, "kind": "special", "name": "Default special",
             "description": "Default special attack.", "effect_id": 1},
            {"id": 2, "kind": "skill", "name": "Default skill",
             "description": "Default skill.", "effect_id": 2},
        ])
        records[3].extend([special_effect, skill_effect])
        original_skills = dict(parameters[3]["skill_ids"])
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            replace_catalog(path, records, indexes)
            self.assertEqual(definition_fixtures.assign_local_special_types(path), 1)
            self.assertEqual(definition_fixtures.assign_local_special_types(path), 0)
            self.assertEqual(definition_fixtures.assign_local_ordinary_skills(path), 1)
            self.assertEqual(definition_fixtures.assign_local_ordinary_skills(path), 0)
            current, _ = definition_fixtures.read(path)
            self.assertEqual(current[1][2]["skill_ids"], original_skills)
            catalog = character_definitions.load(path)
            self.assertEqual(catalog[1]["param"]["em_spat"]["em_geo"], 2)
            self.assertEqual(catalog[1]["param"]["em_spat"]["em_spattribute"], 8)
            self.assertEqual(catalog[1]["param"]["em_spat"]["em_spaticonid"], 29)
            self.assertEqual(catalog[2]["param"]["em_spat"]["em_geo"], 7)
            self.assertEqual(catalog[2]["param"]["em_spat"]["em_spateffectid"], 33)

    def test_character_identity_table_contains_only_identity_fields(self):
        with connect(seed_db()) as db:
            columns = [row[0] for row in db.execute("SHOW COLUMNS FROM characters")]
        self.assertEqual(columns, ["id", "name", "star_id", "collection_no"])

    def test_costume_selection_is_not_a_character_stat(self):
        with connect(seed_db()) as db:
            columns = [row[0] for row in db.execute("SHOW COLUMNS FROM character_parameters")]
        self.assertNotIn("costume_change_id", columns)

    def test_definition_parameters_use_relational_fields_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            path.mysql.verify()
            before, indexes = definition_fixtures.read(path)
            copy = test_db(Path(directory) / "copy")
            replace_catalog(copy, before, indexes)
            after, _ = definition_fixtures.read(copy)
            self.assertEqual(before, after)
            with connect(path) as db:
                for table in ("character_parameters", "skill_effects", "special_effects"):
                    columns = {row[0] for row in db.execute(f"SHOW COLUMNS FROM {table}")}
                    self.assertNotIn("param", columns)
                    self.assertNotIn("awake_param", columns)
                for table in ("characters", "stars", "story_characters"):
                    columns = {row[0] for row in db.execute(f"SHOW COLUMNS FROM {table}")}
                    self.assertIn("star_id", columns)
                    self.assertNotIn("rarity", columns)
                    self.assertNotIn("rarity_id", columns)
                self.assertEqual(list(db.execute(
                    "SELECT star_id, star_level FROM stars ORDER BY star_id").fetchall()),
                    [(0, 1), (2, 2), (3, 3), (4, 4), (5, 5), (6, 6), (7, 7)])

    def test_player_mail_and_gacha_share_mysql_transactions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            fixtures.open_pool(path, "friend", [1])
            player_fixtures.create_save(path, "player", 1)
            catalog = character_definitions.load(path)
            inventory_fixtures.initialize_starter_inventory(
                path, "player", character_definitions.stock_character(catalog, 1, db=seed_db()))
            mail_fixtures.deliver(path, "player", "gift", "subject", "body", "date", False, money=5)
            with mock.patch.object(database.mail.MailTransaction, "mark_mail_opened",
                                   side_effect=StorageConflict("injected")):
                with self.assertRaises(StorageConflict):
                    mail.open_mail(path, "player", "gift")
            self.assertEqual(mail_fixtures.count(path, "player")["notOpenNum"], 1)
            self.assertEqual(wallet.balance(path, "player"), {"money": 0, "anitama": 0})
            self.assertEqual(mail.open_mail(path, "player", "gift")["money"], 5)
            self.assertEqual(mail.open_mail(path, "player", "gift")["money"], 0)
            self.assertEqual(wallet.balance(path, "player")["money"], 5)
            with mock.patch.object(database.gacha.GachaTransaction, "record_draw",
                                   side_effect=StorageConflict("injected")):
                with self.assertRaises(StorageConflict):
                    gacha.draw(path, "player", 1, "failed", catalog=catalog)
            self.assertEqual(character_inventory.count(path, "player"), 1)
            result = gacha.draw(path, "player", 1, "request", catalog=catalog)
            self.assertEqual(gacha.draw(path, "player", 1, "request", catalog=catalog), result)
            self.assertEqual(character_inventory.count(path, "player"), 2)
            path.mysql.verify()
            self.assertEqual(wallet.balance(path, "player")["money"], 5)


if __name__ == "__main__":
    unittest.main()
