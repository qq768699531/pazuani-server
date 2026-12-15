import collections
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

import character_definitions
import character_inventory
import database
import definition_database
import gacha
import mail
import main as server_main
import service
import wallet


class DefinitionDatabaseTests(unittest.TestCase):
    def test_bootstrap_initializes_once_without_overwriting_players_or_definitions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "game.sqlite"
            definition_database.initialize(path)
            database.initialize_saves(path)
            database.create_save(path, "test-player", 1)
            definition_database.initialize(path)
            self.assertTrue(database.save_exists(path, "test-player"))
            catalog = character_definitions.load(path)
            self.assertEqual(len(catalog), 7547)
            self.assertEqual(service.load_story_character(path)[32000]["id"], 32000)

            ordinary = collections.Counter()
            special = collections.Counter()
            for row in catalog.values():
                param = row["param"]
                ordinary[param["em_cnat"]["em_cnattypeid"]] += 1
                ordinary[param["em_cnat2"]["em_cnattypeid"]] += 1
                special[param["em_spat"]["em_geo"]] += 1
            self.assertEqual(ordinary, {56: 7548, 57: 7546})
            self.assertEqual(special, {100: 7547})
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
            self.assertEqual(current[1][0]["skill_ids"]["em_spat"], 1)
            definition_database.assign_specials(path, [(1, 3)])
            current, _ = definition_database.read(path)
            self.assertEqual(current[1][0]["skill_ids"]["em_spat"], 3)
            self.assertEqual(current[1][1]["skill_ids"]["em_spat"], 1)

    def test_simultaneous_first_initialization_preserves_single_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "game.sqlite"
            with ThreadPoolExecutor(max_workers=4) as executor:
                list(executor.map(lambda _: definition_database.initialize(path), range(4)))
            self.assertEqual(len(definition_database.read(path)[0][0]), 7547)
            self.assertEqual(list(Path(directory).glob(".game-init-*.sqlite")), [])

    def test_launcher_passes_same_database_for_runtime_and_definitions(self):
        with tempfile.TemporaryDirectory() as directory:
            with (mock.patch.object(server_main.app, "AccountServer") as server,
                  mock.patch.object(server_main.logging, "basicConfig"),
                  mock.patch.object(server_main.logging.getLogger(), "addHandler")):
                server_main.main(directory)
            path = Path(directory) / "game.sqlite"
            self.assertEqual(server.call_args.args[1], str(path))
            self.assertEqual(len(server.call_args.kwargs["character_catalog"]), 7547)
            self.assertEqual(server.call_args.kwargs["story_characters"][32000]["id"], 32000)

    def test_player_mail_and_gacha_share_the_initialized_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "game.sqlite"
            definition_database.initialize(path)
            database.initialize_saves(path)
            character_inventory.initialize(path)
            gacha.initialize(path)
            wallet.initialize(path)
            mail.initialize(path)
            database.create_save(path, "player", 1)
            catalog = character_definitions.load(path)
            character_inventory.initialize_starter_inventory(
                path, "player", character_definitions.stock_character(catalog, 1))
            mail.deliver(path, "player", "gift", "subject", "body", "date", False, money=5)
            with mock.patch.object(database.MailTransaction, "mark_mail_opened",
                                   side_effect=sqlite3.IntegrityError("injected")):
                with self.assertRaises(sqlite3.IntegrityError):
                    mail.open_mail(path, "player", "gift")
            self.assertEqual(mail.count(path, "player")["notOpenNum"], 1)
            self.assertEqual(wallet.balance(path, "player"), {"money": 0, "anitama": 0})
            self.assertEqual(mail.open_mail(path, "player", "gift")["money"], 5)
            self.assertEqual(mail.open_mail(path, "player", "gift")["money"], 0)
            self.assertEqual(wallet.balance(path, "player")["money"], 5)
            with mock.patch.object(database.GachaTransaction, "record_draw",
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
