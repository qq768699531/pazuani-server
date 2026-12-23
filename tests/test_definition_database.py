import collections
import sqlite3
import tempfile
import unittest
from .isolated_server import run as run_isolated
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest import mock

from game import character_definitions
from game import character_inventory
import database
import database.core
import database.gacha
import database.mail
import database.player
from database import definitions as definition_database
from game import gacha
from game import mail
from game import launcher as server_main
from game import service
from game import tutorial_catalog
from game import wallet
from . import fixtures


class DefinitionDatabaseTests(unittest.TestCase):
    def test_version_mismatch_rebuilds_once_and_preserves_previous_edits_in_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = fixtures.two_databases(directory)
            fixtures.create_saves(paths, [("test-player", 1)])
            users = paths.users.read_bytes()
            story = definition_database.read_story_characters(paths)[0]
            edited = {**story, "name": "Edited before rebuild"}
            definition_database.save_story_character(paths, edited)
            template = Path(directory) / "new.sqlite"
            definition_database.initialize(template)
            # SQLite 文件头第 60 字节起的四字节大端整数是 user_version。
            with template.open("r+b") as file:
                file.seek(60)
                previous = int.from_bytes(file.read(4), "big")
                file.seek(60)
                file.write((previous + 1).to_bytes(4, "big"))

            with ThreadPoolExecutor(max_workers=4) as executor:
                list(executor.map(lambda _: definition_database.initialize(paths, template), range(4)))
            backup, = Path(directory).glob(f"definitions.sqlite.v{previous}.*.bak")
            self.assertEqual(definition_database.read_story_characters(backup), [edited])
            self.assertEqual(definition_database.read_story_characters(paths), [story])
            self.assertEqual(paths.users.read_bytes(), users)
            self.assertTrue(database.player.save_exists(paths, "test-player"))
            self.assertEqual(paths.definitions.read_bytes()[60:64], (previous + 1).to_bytes(4, "big"))

    def test_invalid_template_or_player_database_cannot_trigger_rebuild(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = fixtures.two_databases(directory)
            original = paths.definitions.read_bytes(), paths.users.read_bytes()
            with self.assertRaisesRegex(ValueError, "unrecognized definition database"):
                definition_database.initialize(paths.users)
            with self.assertRaisesRegex(ValueError, "unrecognized definition database"):
                definition_database.initialize(paths.definitions, paths.users)
            self.assertEqual((paths.definitions.read_bytes(), paths.users.read_bytes()), original)
            self.assertEqual(list(Path(directory).glob("*.bak")), [])

    def test_bootstrap_initializes_once_without_overwriting_players_or_definitions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = fixtures.two_databases(directory)
            database.player.initialize_saves(path)
            database.player.create_save(path, "test-player", 1)
            definition_database.initialize(path)
            self.assertTrue(database.player.save_exists(path, "test-player"))
            catalog = character_definitions.load(path)
            self.assertEqual(len(catalog), 7547)
            self.assertEqual(service.load_story_character(path)[32000]["id"], 32000)

            ordinary = collections.Counter()
            special = collections.Counter()
            for row in catalog.values():
                param = row["param"]
                ordinary[param["em_cnat"]["em_cnattypeid"]] += 1
                ordinary[param["em_cnat2"]["em_cnattypeid"]] += 1
                self.assertIn(param["em_cnat3"]["em_cnattypeid"], (56, 57))
                self.assertIn(param["em_cnat4"]["em_cnattypeid"], (56, 57))
                special[param["em_spat"]["em_geo"]] += 1
            self.assertEqual(ordinary, {56: 7548, 57: 7546})
            self.assertEqual(set(special), set(range(1, 21)))
            self.assertEqual(sum(special.values()), 7547)
            self.assertEqual(special, collections.Counter(identifier % 20 + 1 for identifier in catalog))
            for character_id in (1, 2, 3):
                stock = character_definitions.stock_character(catalog, character_id)
                self.assertEqual(character_inventory._clone_issues(stock), [])
                stock["param"]["em_cnat"]["em_cnatname"] = "changed"
                self.assertNotEqual(stock["param"]["em_cnat"]["em_cnatname"],
                                    catalog[character_id]["param"]["em_cnat"]["em_cnatname"])

    def test_existing_unrecognized_file_is_never_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "game.sqlite"
            original = b"not a database"
            path.write_bytes(original)
            with self.assertRaises(sqlite3.DatabaseError):
                definition_database.initialize(path)
            self.assertEqual(path.read_bytes(), original)

    def test_story_definition_edits_persist_without_entering_character_catalog(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "game.sqlite"
            definition_database.initialize(path)
            story = service.load_story_character(path)[32000]
            story["name"] = "Edited story character"
            definition_database.save_story_character(path, story)
            definition_database.initialize(path)
            self.assertEqual(service.load_story_character(path)[32000], story)
            self.assertNotIn(32000, character_definitions.load(path))
            with self.assertRaisesRegex(ValueError, "invalid story character definition"):
                definition_database.save_story_character(path, {**story, "model_id": 2147483647})
            self.assertEqual(service.load_story_character(path)[32000], story)

    def test_tutorial_edits_survive_initialization_and_invalid_edits_do_not_apply(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "game.sqlite"
            definition_database.initialize(path)
            catalog = character_definitions.load(path)
            rows = definition_database.read_tutorials(path)
            rows[0]["character_id"] = 2
            tutorial_catalog.save(path, rows, catalog)
            definition_database.initialize(path)
            self.assertEqual(tutorial_catalog.load(path, catalog)[0]["character_id"], 2)
            rows[0]["character_id"] = 2147483647
            with self.assertRaises(ValueError):
                tutorial_catalog.save(path, rows, catalog)
            self.assertEqual(tutorial_catalog.load(path, catalog)[0]["character_id"], 2)

    def test_assignment_batch_rolls_back_on_invalid_character(self):
        records, indexes = definition_database.read(definition_database.DEFAULT_PATH)
        special = next(row for row in records[2] if row["kind"] == "special")
        effect = next(row for row in records[3] if row["kind"] == "special")
        records[2].append({**special, "id": 3, "effect_id": 3})
        records[3].append({**effect, "id": 3})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "game.sqlite"
            definition_database.create(path, records, indexes)
            with self.assertRaisesRegex(ValueError, "unknown character_id"):
                definition_database.assign_specials(path, [(1, 3), (2147483647, 3)])
            current, _ = definition_database.read(path)
            original_id = records[1][0]["skill_ids"]["em_spat"]
            other_id = records[1][1]["skill_ids"]["em_spat"]
            self.assertEqual(current[1][0]["skill_ids"]["em_spat"], original_id)
            definition_database.assign_specials(path, [(1, 3)])
            current, _ = definition_database.read(path)
            self.assertEqual(current[1][0]["skill_ids"]["em_spat"], 3)
            self.assertEqual(current[1][1]["skill_ids"]["em_spat"], other_id)

    def test_local_loadout_generation_preserves_explicit_choices_and_is_idempotent(self):
        records, indexes = definition_database.read(definition_database.DEFAULT_PATH)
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
            path = Path(directory) / "game.sqlite"
            definition_database.create(path, records, indexes)
            self.assertEqual(definition_database.assign_local_special_types(path), 1)
            self.assertEqual(definition_database.assign_local_special_types(path), 0)
            self.assertEqual(definition_database.assign_local_ordinary_skills(path), 1)
            self.assertEqual(definition_database.assign_local_ordinary_skills(path), 0)
            current, _ = definition_database.read(path)
            self.assertEqual(current[1][2]["skill_ids"], original_skills)
            catalog = character_definitions.load(path)
            self.assertEqual(catalog[1]["param"]["em_spat"]["em_geo"], 2)
            self.assertEqual(catalog[1]["param"]["em_spat"]["em_spattribute"], 8)
            self.assertEqual(catalog[1]["param"]["em_spat"]["em_spaticonid"], 29)
            self.assertEqual(catalog[2]["param"]["em_spat"]["em_geo"], 7)
            self.assertEqual(catalog[2]["param"]["em_spat"]["em_spateffectid"], 33)

    def test_simultaneous_first_initialization_preserves_single_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "game.sqlite"
            with ThreadPoolExecutor(max_workers=4) as executor:
                list(executor.map(lambda _: definition_database.initialize(path), range(4)))
            self.assertEqual(len(definition_database.read(path)[0][0]), 7547)
            self.assertEqual(list(Path(directory).glob(".game-init-*.sqlite")), [])

    def test_launcher_separates_user_and_definition_databases(self):
        with tempfile.TemporaryDirectory() as directory:
            with (mock.patch.object(server_main.account_server, "AccountServer") as server,
                  mock.patch.object(server_main.logging, "basicConfig"),
                  mock.patch.object(server_main.logging.getLogger(), "addHandler")):
                run_isolated(directory)
            paths = server.call_args.args[1]
            self.assertEqual(paths.users, Path(directory) / "users.sqlite")
            self.assertEqual(paths.definitions, Path(directory) / "definitions.sqlite")
            self.assertEqual(len(server.call_args.kwargs["character_catalog"]), 7547)
            self.assertEqual(server.call_args.kwargs["story_characters"][32000]["id"], 32000)

    def test_definition_parameters_use_relational_fields_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "definitions.sqlite"
            definition_database.initialize(path)
            before, indexes = definition_database.read(path)
            copy = Path(directory) / "copy.sqlite"
            definition_database.create(copy, before, indexes)
            after, _ = definition_database.read(copy)
            self.assertEqual(before, after)
            with closing(sqlite3.connect(path)) as db:
                for table in ("character_parameters", "skill_effects", "special_effects"):
                    columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
                    self.assertNotIn("param", columns)
                    self.assertNotIn("awake_param", columns)
                for table in ("characters", "character_parameters", "stars", "story_characters"):
                    columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
                    self.assertIn("star_id", columns)
                    self.assertNotIn("rarity", columns)
                    self.assertNotIn("rarity_id", columns)
                self.assertIn((0, 1), db.execute(
                    "SELECT star_id, star_level FROM stars").fetchall())

    def test_existing_legacy_database_is_not_replaced_or_opened(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "game.sqlite"
            original = b"existing legacy data"
            path.write_bytes(original)
            # The launcher creates a fresh database pair alongside an unused legacy file.
            with (mock.patch.object(server_main.account_server, "AccountServer") as server,
                  mock.patch.object(server_main.logging, "basicConfig"),
                  mock.patch.object(server_main.logging.getLogger(), "addHandler")):
                run_isolated(directory)
            self.assertEqual(path.read_bytes(), original)
            paths = server.call_args.args[1]
            self.assertTrue(paths.users.is_file())
            self.assertTrue(paths.definitions.is_file())
            with closing(sqlite3.connect(paths.definitions)) as db:
                tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertFalse(tables & {"monster_definitions", "resource_only_characters"})

    def test_existing_single_database_is_not_silently_paired_with_new_data(self):
        for existing, missing in (("users.sqlite", "definitions.sqlite"),
                                  ("definitions.sqlite", "users.sqlite")):
            with self.subTest(existing=existing), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / existing
                path.write_bytes(b"existing data")
                with self.assertRaisesRegex(ValueError, "database is missing"):
                    run_isolated(directory)
                self.assertEqual(path.read_bytes(), b"existing data")
                self.assertFalse((Path(directory) / missing).exists())

    def test_cross_database_write_transaction_locks_both_files(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = temporary.name
        paths = fixtures.two_databases(directory)
        database.player.initialize_saves(paths)
        database.player.create_save(paths, "player", 1)
        with database.core.connect(paths) as connection:
            connection.execute(database.core._sql("begin_write_transaction"))
            for path, statement, params in (
                (paths.users, database.core._sql("create_save_01"), ("other", 1)),
                (paths.definitions, definition_database._SQL["upsert_story_character"],
                 (32000, "new", 1, 0)),
            ):
                with self.subTest(path=path), closing(sqlite3.connect(path, timeout=0)) as other:
                    self.assertRaises(sqlite3.OperationalError, other.execute, statement, params)
            connection.rollback()
        self.assertTrue(database.player.save_exists(paths, "player"))
        self.assertEqual(service.load_story_character(paths)[32000]["name"], "チュート丸")

    def test_player_mail_and_gacha_use_separate_databases(self):
        with tempfile.TemporaryDirectory() as directory:
            path = fixtures.two_databases(directory)
            database.player.initialize_saves(path)
            character_inventory.initialize(path)
            gacha.initialize(path)
            fixtures.open_pool(path, "friend", [1])
            wallet.initialize(path)
            mail.initialize(path)
            database.player.create_save(path, "player", 1)
            catalog = character_definitions.load(path)
            character_inventory.initialize_starter_inventory(
                path, "player", character_definitions.stock_character(catalog, 1))
            mail.deliver(path, "player", "gift", "subject", "body", "date", False, money=5)
            with mock.patch.object(database.mail.MailTransaction, "mark_mail_opened",
                                   side_effect=sqlite3.IntegrityError("injected")):
                with self.assertRaises(sqlite3.IntegrityError):
                    mail.open_mail(path, "player", "gift")
            self.assertEqual(mail.count(path, "player")["notOpenNum"], 1)
            self.assertEqual(wallet.balance(path, "player"), {"money": 0, "anitama": 0})
            self.assertEqual(mail.open_mail(path, "player", "gift")["money"], 5)
            self.assertEqual(mail.open_mail(path, "player", "gift")["money"], 0)
            self.assertEqual(wallet.balance(path, "player")["money"], 5)
            with mock.patch.object(database.gacha.GachaTransaction, "record_draw",
                                   side_effect=sqlite3.IntegrityError("injected")):
                with self.assertRaises(sqlite3.IntegrityError):
                    gacha.draw(path, "player", 1, "failed", catalog=catalog)
            self.assertEqual(character_inventory.count(path, "player"), {"num": 1})
            result = gacha.draw(path, "player", 1, "request", catalog=catalog)
            self.assertEqual(gacha.draw(path, "player", 1, "request", catalog=catalog), result)
            self.assertEqual(character_inventory.count(path, "player"), {"num": 2})
            definition_database.initialize(path)
            self.assertEqual(wallet.balance(path, "player")["money"], 5)


if __name__ == "__main__":
    unittest.main()
