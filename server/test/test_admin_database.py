import tempfile
import unittest
from pathlib import Path

from database import admin_definitions as admin_database
import character_definitions
import character_collection
import character_inventory
import database
import database.player
from database import definitions as definition_database
from . import fixtures


class AdminDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = fixtures.two_databases(self.directory.name)
        database.player.initialize_saves(self.path)
        character_inventory.initialize(self.path)

    def test_search_detail_and_edit_character(self):
        page = admin_database.list_characters(self.path, "1", 1)
        self.assertEqual(page["characters"][0]["id"], 1)
        self.assertEqual(admin_database.character_detail(self.path, 1)["star_level"], 1)
        before = character_definitions.load(self.path)
        result, _ = admin_database.update_characters(self.path, [
            {"id": 1, "name": "改名", "attribute": 4, "skill_1": 2001},
        ])
        self.assertEqual(result[1]["name"], "改名")
        self.assertEqual(result[1]["param"]["em_name"], "改名")
        self.assertEqual(result[1]["param"]["em_attribute"], 4)
        self.assertEqual(result[1]["param"]["em_cnat"]["em_cnattypeid"], 57)
        self.assertEqual(result[2], before[2])
        self.assertEqual(character_definitions.load(self.path)[1], result[1])

    def test_invalid_batch_rolls_back_every_character(self):
        before = character_definitions.load(self.path)
        for change in (
                [{"id": 1, "name": "Changed"}, {"id": 2, "attribute": 5}],
                [{"id": 1, "skill_1": 1}],
                [{"id": 1, "skill_1": 2}],
                [{"id": 1, "name": ""}],
                [{"id": 1, "attribute": True}],
                [{"id": 1, "special_id": 1}],
                [{"id": 1, "name": "A"}, {"id": 1, "name": "B"}]):
            with self.subTest(change=change), self.assertRaises(ValueError):
                admin_database.update_characters(self.path, change)
            self.assertEqual(character_definitions.load(self.path), before)

    def test_skill_editor_cannot_remove_text_required_by_character_status(self):
        skill = next(row for row in admin_database.skill_library(self.path)["records"]
                     if row["kind"] == "special" and 1 <= row["param"]["em_geo"] <= 20)
        with self.assertRaisesRegex(ValueError, "invalid skill text"):
            admin_database.update_skill_text(self.path, skill["id"], "special", skill["name"], "",
                {"name": skill["name"], "description": skill["description"]})
        unchanged = next(row for row in admin_database.skill_library(self.path)["records"]
                         if row["kind"] == "special" and row["id"] == skill["id"])
        self.assertEqual(unchanged, skill)

    def test_all_special_types_and_four_slots_survive_reinitialization(self):
        before = character_definitions.load(self.path)
        changes = [{"id": number, "special": {"em_geo": number},
                    "skill_1": 2001, "skill_2": 2000,
                    "skill_3": 2000, "skill_4": 2001} for number in range(1, 21)]
        changes[0]["special"].update({"em_spattribute": 4, "em_spaticonid": 8, "em_spateffectid": 12})
        catalog, _ = admin_database.update_characters(self.path, changes)
        definition_database.initialize(self.path)
        reloaded = character_definitions.load(self.path)
        for number in range(1, 21):
            param = reloaded[number]["param"]
            self.assertEqual(param["em_spat"]["em_geo"], number)
            self.assertEqual(param["em_cnat"]["em_cnattypeid"], 57)
            self.assertEqual(param["em_cnat2"]["em_cnattypeid"], 56)
            self.assertEqual(param["em_cnat3"]["em_cnattypeid"], 56)
            self.assertEqual(param["em_cnat4"]["em_cnattypeid"], 57)
            if number != 1:
                for field in ("em_spattribute", "em_spaticonid", "em_spateffectid"):
                    self.assertEqual(param["em_spat"][field], before[number]["param"]["em_spat"][field])
        self.assertEqual(reloaded[1]["param"]["em_spat"]["em_spattribute"], 4)
        self.assertEqual(reloaded[1]["param"]["em_spat"]["em_spaticonid"], 8)
        self.assertEqual(reloaded[1]["param"]["em_spat"]["em_spateffectid"], 12)
        self.assertEqual(reloaded[21], before[21])
        self.assertEqual(catalog[1], reloaded[1])
        with self.assertRaises(ValueError):
            admin_database.update_characters(self.path, [
                {"id": 1, "special": {"em_geo": 2}}, {"id": 2, "special": {"em_geo": 21}}])
        self.assertEqual(character_definitions.load(self.path)[1], reloaded[1])

    def test_collection_fields_preserve_identity_inventory_and_formation(self):
        database.player.initialize_saves(self.path)
        database.player.create_save(self.path, "player", 1)
        character_inventory.initialize(self.path)
        before = character_definitions.load(self.path)
        character_inventory.initialize_starter_inventory(
            self.path, "player", character_definitions.stock_character(before, 1))
        stock = character_inventory.stock(self.path, "player", before)
        formation = character_inventory.equip_data(self.path, "player", before)
        before_param = before[1]["param"]
        detail = admin_database.character_detail(self.path, 1)
        self.assertEqual(detail["revision"], admin_database.list_characters(self.path, "1", 1)["characters"][0]["revision"])
        changed, revisions = admin_database.update_characters(self.path, [
            {"id": 1, "expected": detail["revision"], "collection_no": 90000, "collection_visible": False},
            {"id": 2, "collection_visible": False},
        ])
        self.assertEqual(changed[1]["collection_no"], 90000)
        self.assertEqual(changed[1]["param"], before_param)
        entries = character_collection.from_stock(stock, changed)["chara_array"]
        self.assertNotIn(1, [row["param"]["em_id"] for row in entries])
        self.assertNotIn(2, [row["param"]["em_id"] for row in entries])
        self.assertEqual(character_inventory.stock(self.path, "player", changed), stock)
        self.assertEqual(character_inventory.equip_data(self.path, "player", changed), formation)
        with self.assertRaisesRegex(ValueError, "duplicate collection number"):
            admin_database.update_characters(self.path, [
                {"id": 1, "name": "rolled back"}, {"id": 2, "collection_no": 90000}])
        definition_database.initialize(self.path)
        reloaded = character_definitions.load(self.path)
        self.assertEqual(reloaded[1], changed[1])
        self.assertFalse(reloaded[1]["collection_visible"])
        self.assertEqual(reloaded[1]["id"], 1)
        self.assertEqual(reloaded[1]["model_id"], before[1]["model_id"])
        restored, _ = admin_database.update_characters(self.path, [
            {"id": 1, "expected": revisions[1], "collection_visible": True}])
        entry = next(row for row in character_collection.from_stock(stock, restored)["chara_array"]
                     if row["param"]["em_id"] == 1)
        self.assertEqual((entry["collection_no"], entry["got_flag"]), (90000, True))
        self.assertEqual(character_inventory.stock(self.path, "player", restored), stock)
        self.assertEqual(character_inventory.equip_data(self.path, "player", restored), formation)

    def test_collection_numbers_can_be_swapped_atomically(self):
        first = admin_database.character_detail(self.path, 1)
        second = admin_database.character_detail(self.path, 2)
        catalog, _ = admin_database.update_characters(self.path, [
            {"id": 1, "expected": first["revision"], "collection_no": second["collection_no"]},
            {"id": 2, "expected": second["revision"], "collection_no": first["collection_no"]}])
        self.assertEqual(catalog[1]["collection_no"], second["collection_no"])
        self.assertEqual(catalog[2]["collection_no"], first["collection_no"])


if __name__ == "__main__":
    unittest.main()
