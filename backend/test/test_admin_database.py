import tempfile
import unittest
from pathlib import Path

from database import admin_definitions as admin_database
import character_definitions
import character_collection
import character_inventory
import character_synthesis
import database
import database.player
import gacha
from database import definitions as definition_database
from . import fixtures


class AdminDatabaseTests(unittest.TestCase):
    def test_event_names_stars_and_client_symbols(self):
        catalog = character_definitions.load(self.path)
        self.assertEqual(catalog[162]["param"]["em_name"], "信長")
        for identifier, level in ((2966, 5), (2967, 6), (2968, 7), (3302, 4), (3402, 4)):
            row = catalog[identifier]
            self.assertEqual(row["star_level"], level)
            self.assertEqual(row["param"]["rarity_id"], row["star_id"])
        symbols = admin_database.skill_library(self.path)["client_symbols"]
        self.assertEqual(set(symbols["PuzzleSkillType"]), set(range(127)))
        self.assertEqual(set(symbols["PuzzleSpecialType"]), set(range(20)))
        self.assertEqual(set(symbols["EmSpatid"]), set(range(1, 101)))
        self.assertEqual(symbols["GlobalWork.CharaAttr"][0], "FLAME")
        self.assertEqual(symbols["PuzzleSkillType"][55], "MASS_UP_INVALID")
        self.assertEqual(symbols["EmSpatid"][100], "TENTOTU_MAGIC")

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = fixtures.two_databases(self.directory.name)
        database.player.initialize_saves(self.path)
        character_inventory.initialize(self.path)

    def test_resource_choices_and_special_link(self):
        from types import SimpleNamespace
        from admin import resources
        from resource_catalog import ROOT_PATH

        prefix = ROOT_PATH + "/Android/UI/img_character/texture_char/No_"
        catalog = SimpleNamespace(files={prefix + name for name in (
            "2147483647.assetbundle", "2147483647.assetbundle/../other", "2147483648.assetbundle")})
        page = resources.choices(self.path, catalog, "kind=model&q=214748364")
        self.assertEqual(page["items"], [{"id": 2147483647, "selectable": False, "images": ["portrait"]}])
        for query in ("kind=model&q=../", "kind=model&page=0", "kind=skill", "kind=model&kind=special"):
            with self.assertRaises(ValueError):
                resources.choices(self.path, catalog, query)
        self.assertEqual(resources.choices(self.path, catalog, "kind=special")["total"], 20)
        effect = next(e for e in admin_database.skill_library(self.path)["effects"]
                      if e["kind"] == "special" and e["values"]["em_geo"] != "20")
        args = self.path, effect["id"], "special"
        with self.assertRaises(ValueError):
            admin_database.update_skill_effect(*args, {"em_geo": "21"}, effect["revision"])
        admin_database.update_skill_effect(*args, {"em_geo": "20"}, effect["revision"])
        saved = next(e for e in admin_database.skill_library(self.path)["effects"] if e["id"] == effect["id"])
        self.assertEqual(saved["values"], {**effect["values"], "em_geo": "20"})

    def test_character_list_pages_ten_at_a_time_without_truncating(self):
        first = admin_database.list_characters(self.path, "", 1)
        self.assertEqual(first["page_size"], 10)
        self.assertEqual(len(first["characters"]), 10)
        self.assertGreater(first["total"], 10)
        second = admin_database.list_characters(self.path, "", 2)
        self.assertEqual([row["id"] for row in first["characters"]], list(range(1, 11)))
        self.assertEqual([row["id"] for row in second["characters"]], list(range(11, 21)))
        last_page = (first["total"] + first["page_size"] - 1) // first["page_size"]
        last = admin_database.list_characters(self.path, "", last_page)
        self.assertEqual(len(last["characters"]), first["total"] - (last_page - 1) * first["page_size"])
        self.assertEqual(admin_database.list_characters(self.path, "1", 1)["characters"][0]["id"], 1)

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

    def test_statistics_edit_conflict_ranges_and_other_fields(self):
        detail = admin_database.character_detail(self.path, 1)
        original = character_definitions.load(self.path)
        catalog, result = admin_database.update_character_statistics(
            self.path, 1, {"em_hpmini": str(2 ** 32), "em_atmax": "321"},
            detail["statistics_revision"])
        self.assertEqual(catalog[1]["param"]["em_hpmini"], 2 ** 32)
        self.assertEqual(result["values"]["em_atmax"], "321")
        self.assertEqual(catalog[2], original[2])
        self.assertEqual(character_definitions.load(self.path)[1], catalog[1])
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.update_character_statistics(
                self.path, 1, {"em_hpmax": "123"}, detail["statistics_revision"])
        for value in ("9223372036854775808", "1.5", "--1", "9" * 100):
            with self.subTest(value=value), self.assertRaises(ValueError):
                admin_database.update_character_statistics(
                    self.path, 1, {"em_hpmini": value}, result["revision"])
        with self.assertRaises(ValueError):
            admin_database.update_character_statistics(
                self.path, 1, {"em_atmax": "2147483648"}, result["revision"])
        self.assertEqual(character_definitions.load(self.path)[1], catalog[1])

    def test_level_cap_is_validated_and_protects_owned_instances(self):
        detail = admin_database.character_detail(self.path, 1)
        old = int(detail["statistics"]["em_maxlv"])
        maximum = 10 if old != 10 else 11
        with self.assertRaisesRegex(ValueError, "between"):
            admin_database.update_character_statistics(
                self.path, 1, {"em_maxlv": "0"}, detail["statistics_revision"])
        catalog, updated = admin_database.update_character_statistics(
            self.path, 1, {"em_maxlv": str(maximum)}, detail["statistics_revision"])
        self.assertEqual(catalog[1]["param"]["em_maxlv"], maximum)
        database.player.create_save(self.path, "player", 1)
        character_inventory.initialize_starter_inventory(
            self.path, "player", character_definitions.stock_character(catalog, 1))
        with self.assertRaisesRegex(ValueError, "instances"):
            admin_database.update_character_statistics(
                self.path, 1, {"em_maxlv": str(maximum + 1)}, updated["revision"])
        self.assertEqual(character_definitions.load(self.path)[1]["param"]["em_maxlv"], maximum)

    def test_initial_awakening_values_change_only_new_instances(self):
        catalog = character_definitions.load(self.path)
        database.player.create_save(self.path, "player", 1)
        character_inventory.initialize_starter_inventory(
            self.path, "player", character_definitions.stock_character(catalog, 1))
        stock = character_inventory.stock(self.path, "player", catalog)
        before = catalog[1]["awake_param"].copy()
        detail = admin_database.character_detail(self.path, 1)
        maximum = character_synthesis.load_rules(self.path)["awakening_max_level"]
        catalog, result = admin_database.update_character_initial_values(
            self.path, 1, {"hp_up": "123", "atk_up": "234", "rec_up": "345",
                           "cost": "12", "lv": str(maximum)}, detail["initial_revision"])
        self.assertEqual(character_inventory.stock(self.path, "player", catalog), stock)
        new = character_definitions.stock_character(catalog, 1, 123, db=self.path)
        self.assertEqual(new["awake_param"], {**before, "hp_up": 123, "atk_up": 234, "rec_up": 345,
                                               "cost": 12, "lv": maximum, "lv_max": True})
        self.assertEqual(character_definitions.load(self.path), catalog)
        for changes in ({"lv": str(maximum + 1)}, {"hp_up": "-1"}, {"cost": "2147483648"},
                        {"lv": True}, {"sp_up": "1"}, {"awake_model_id": "1"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                admin_database.update_character_initial_values(self.path, 1, changes, result["revision"])
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.update_character_initial_values(self.path, 1, {"cost": "2"}, detail["initial_revision"])
        self.assertEqual(character_definitions.load(self.path), catalog)

    def test_model_edit_requires_existing_model_and_protects_history_and_story(self):
        gacha.initialize(self.path)
        catalog = character_definitions.load(self.path)
        detail = admin_database.character_detail(self.path, 1)
        with self.assertRaisesRegex(ValueError, "existing character"):
            admin_database.update_character_initial_values(
                self.path, 1, {"model_id": "2147483647"}, detail["initial_revision"])
        database.player.create_save(self.path, "player", 1)
        with self.assertRaisesRegex(ValueError, "player data"):
            admin_database.update_character_initial_values(
                self.path, 1, {"model_id": str(catalog[2]["model_id"])}, detail["initial_revision"])
        database.player.delete_save(self.path, "player")
        story = next(row for row in definition_database.read_story_characters(self.path)
                     if sum(character["model_id"] == row["model_id"] for character in catalog.values()) == 1)
        character = next(row for row in catalog.values() if row["model_id"] == story["model_id"])
        other_model = next(row["model_id"] for row in catalog.values() if row["model_id"] != story["model_id"])
        story_detail = admin_database.character_detail(self.path, character["id"])
        with self.assertRaisesRegex(ValueError, "story"):
            admin_database.update_character_initial_values(
                self.path, character["id"], {"model_id": str(other_model)}, story_detail["initial_revision"])
        target = next(row for row in catalog.values() if row["model_id"] != story["model_id"]
                      and row["id"] != character["id"])
        target_detail = admin_database.character_detail(self.path, target["id"])
        changed, result = admin_database.update_character_initial_values(
            self.path, target["id"], {"model_id": str(story["model_id"])}, target_detail["initial_revision"])
        self.assertEqual(changed[target["id"]]["model_id"], story["model_id"])
        self.assertEqual(changed[target["id"]]["param"]["model_id"], story["model_id"])
        self.assertEqual(character_definitions.load(self.path), changed)
        self.assertEqual(admin_database.character_detail(self.path, target["id"])["initial_revision"], result["revision"])

    def test_growth_rates_preserve_other_fields_and_check_ranges(self):
        detail = admin_database.character_detail(self.path, 1)
        before = character_definitions.load(self.path)
        catalog, result = admin_database.update_character_statistics(
            self.path, 1, {"em_hprate": "-1.25e2", "em_defrate": "1e308"}, detail["statistics_revision"])
        self.assertEqual(catalog[1]["param"]["em_hprate"], -125.0)
        self.assertEqual(character_definitions.load(self.path)[1], catalog[1])
        self.assertEqual(catalog[2], before[2])
        for invalid in ("1e309", "1.1e308", "1e-999", "NaN", "true", "1 2", "9" * 65):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                admin_database.update_character_statistics(
                    self.path, 1, {"em_hprate": invalid}, result["revision"])
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.update_character_statistics(
                self.path, 1, {"em_atrate": "1"}, detail["statistics_revision"])
        self.assertEqual(character_definitions.load(self.path)[1], catalog[1])

    def test_effect_edit_preserves_other_values_and_shared_references(self):
        library = admin_database.skill_library(self.path)
        effect = next(item for item in library["effects"] if item["kind"] == "skill" and item["references"])
        source = next(item for item in library["records"] if item["id"] in effect["references"])
        if source["param"]["em_cnattypeid"] in (56, 57):
            admin_database.copy_skill(self.path, 99998, "skill", source["id"], source["revision"])
        before = definition_database.read(self.path)[0]
        catalog, result = admin_database.update_skill_effect(
            self.path, effect["id"], "skill", {"em_cnat_red": "-1.25e2", "em_cnat_pink": "-2147483648"},
            effect["revision"])
        self.assertEqual(result["values"]["em_cnat_red"], "-125.0")
        after = definition_database.read(self.path)[0]
        old_effect = next(item for item in before[3] if item["id"] == effect["id"])
        new_effect = next(item for item in after[3] if item["id"] == effect["id"])
        self.assertEqual(new_effect["param"], {**old_effect["param"], "em_cnat_red": -125.0,
                                                "em_cnat_pink": -(2 ** 31)})
        self.assertEqual(before[2], after[2])
        self.assertEqual(character_definitions.load(self.path), catalog)
        self.assertEqual(set(result["skill_revisions"]),
                         {str(row["id"]) for row in before[2] if row["effect_id"] == effect["id"]})
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.update_skill_effect(self.path, effect["id"], "skill",
                                               {"em_cnat_blue": "1"}, effect["revision"])
        for changes in ({"em_cnat_pink": "2147483648"}, {"em_cnat_red": "1e309"},
                        {"em_cnat_red": "1e-999"}, {"em_cnat_red": True}, {"unknown": "1"},
                        {"em_cnattypeid": "128"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                admin_database.update_skill_effect(self.path, effect["id"], "skill", changes, result["revision"])
        self.assertEqual(definition_database.read(self.path)[0], after)
        special = next(item for item in library["effects"] if item["kind"] == "special")
        _, updated = admin_database.update_skill_effect(
            self.path, special["id"], "special", {"em_spattribute": "-2147483648"}, special["revision"])
        self.assertEqual(updated["values"]["em_spattribute"], "-2147483648")
        self.assertEqual(next(row for row in admin_database.skill_library(self.path)["effects"]
                              if row["id"] == special["id"])["revision"], updated["revision"])

    def test_character_copy_preserves_template_and_checks_conflicts(self):
        source = admin_database.character_detail(self.path, 1)
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.copy_character(self.path, 99998, 1, 99998, "stale")
        with self.assertRaisesRegex(ValueError, "duplicate collection number"):
            admin_database.copy_character(self.path, 99998, 1, source["collection_no"], source["copy_revision"])
        before = character_definitions.load(self.path)
        catalog = admin_database.copy_character(self.path, 99998, 1, 99998, source["copy_revision"])
        self.assertEqual(catalog[1], before[1])
        self.assertEqual(catalog[99998]["model_id"], before[1]["model_id"])
        self.assertEqual(catalog[99998]["param"]["em_id"], 99998)
        self.assertEqual(catalog[99998]["collection_no"], 99998)
        self.assertEqual(character_definitions.load(self.path)[99998], catalog[99998])
        self.assertEqual(admin_database.character_detail(self.path, 99998)["grace_max"], source["grace_max"])
        with self.assertRaisesRegex(ValueError, "identifier already exists"):
            admin_database.copy_character(self.path, 99998, 1, 99997, source["copy_revision"])

    def test_character_delete_rejects_references_and_player_history(self):
        gacha.initialize(self.path)
        source = admin_database.character_detail(self.path, 1)
        admin_database.copy_character(self.path, 99998, 1, 99998, source["copy_revision"])
        copied = admin_database.character_detail(self.path, 99998)
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.delete_character(self.path, 99998, "stale")
        tutorials = definition_database.read_tutorials(self.path)
        definition_database.save_tutorials(self.path, tutorials + [
            {"selection": 99998, "character_id": 99998, "stories": []}])
        with self.assertRaisesRegex(ValueError, "referenced"):
            admin_database.delete_character(self.path, 99998, copied["copy_revision"])
        definition_database.save_tutorials(self.path, tutorials)
        rules = character_synthesis.load_rules(self.path)
        rules["awakening_materials"].append({"chara_id": 99998, "rarity": 1})
        definition_database.save_rules(self.path, "character_synthesis_rules", rules)
        with self.assertRaisesRegex(ValueError, "awakening"):
            admin_database.delete_character(self.path, 99998, copied["copy_revision"])
        rules["awakening_materials"].pop()
        definition_database.save_rules(self.path, "character_synthesis_rules", rules)
        database.player.create_save(self.path, "player", 1)
        with self.assertRaisesRegex(ValueError, "player data"):
            admin_database.delete_character(self.path, 99998, copied["copy_revision"])
        database.player.delete_save(self.path, "player")
        admin_database.delete_character(self.path, 99998, copied["copy_revision"])
        self.assertNotIn(99998, character_definitions.load(self.path))

    def test_star_deletion_requires_current_unreferenced_definition(self):
        gacha.initialize(self.path)
        admin_database.update_star(self.path, 99999, 3, None)
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.delete_star(self.path, 99999, 4)
        detail = admin_database.character_detail(self.path, 1)
        with self.assertRaisesRegex(ValueError, "referenced"):
            admin_database.delete_star(self.path, detail["star_id"], detail["star_level"])
        database.player.create_save(self.path, "player", 1)
        catalog = character_definitions.load(self.path)
        character_inventory.initialize_starter_inventory(
            self.path, "player", character_definitions.stock_character(catalog, 1))
        with self.assertRaisesRegex(ValueError, "player data"):
            admin_database.delete_star(self.path, 99999, 3)
        database.player.delete_save(self.path, "player")
        admin_database.delete_star(self.path, 99999, 3)
        self.assertNotIn(99999, {row["star_id"] for row in admin_database.stars(self.path)})

    def test_star_listing_search_detail_and_pagination(self):
        initial = admin_database.stars(self.path)
        for index in range(55):
            admin_database.update_star(self.path, 100000 + index, 200000 + index, None)
        first = admin_database.list_stars(self.path, "", 1)
        self.assertEqual(first["page_size"], 50)
        self.assertEqual(first["total"], len(initial) + 55)
        self.assertEqual(len(first["stars"]), 50)
        self.assertEqual(first["stars"], sorted(first["stars"], key=lambda row: row["star_id"]))
        second = admin_database.list_stars(self.path, "", 2)
        self.assertEqual(len(second["stars"]), first["total"] - 50)
        self.assertEqual(
            [row["star_id"] for row in first["stars"] + second["stars"]],
            sorted([row["star_id"] for row in initial] + [100000 + index for index in range(55)]))
        self.assertEqual(admin_database.list_stars(self.path, "100042", 1)["stars"],
                         [{"star_id": 100042, "star_level": 200042}])
        self.assertEqual(admin_database.list_stars(self.path, "200042", 1)["stars"],
                         [{"star_id": 100042, "star_level": 200042}])
        self.assertEqual(admin_database.list_stars(self.path, "999999", 1)["total"], 0)
        self.assertEqual(admin_database.star_definition(self.path, 100042),
                         {"star_id": 100042, "star_level": 200042})
        with self.assertRaises(LookupError):
            admin_database.star_definition(self.path, 999999)
        for invalid in (-1, 2 ** 31, "100042", True):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                admin_database.star_definition(self.path, invalid)
        with self.assertRaises(ValueError):
            admin_database.list_stars(self.path, "", 0)
        with self.assertRaises(ValueError):
            admin_database.list_stars(self.path, "", True)
        with self.assertRaises(ValueError):
            admin_database.list_stars(self.path, "x" * 101, 1)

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

    def test_skill_copy_and_delete_protect_references_and_versions(self):
        gacha.initialize(self.path)
        library = admin_database.skill_library(self.path)["records"]
        source = next(row for row in library if row["kind"] == "skill"
                      and row["param"]["em_cnattypeid"] in (56, 57))
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.copy_skill(self.path, 99998, "skill", source["id"], "stale")
        admin_database.copy_skill(self.path, 99998, "skill", source["id"], source["revision"])
        special = next(row for row in library if row["kind"] == "special" and 1 <= row["param"]["em_geo"] <= 20)
        admin_database.copy_skill(self.path, 99997, "special", special["id"], special["revision"])
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(self.path.definitions)) as db, db:
            db.execute("INSERT INTO special_effects VALUES (1, 100, 0, 0, 0)")
            db.execute("INSERT INTO specials VALUES (1, 'Legacy special', 'Unused legacy placeholder.', 1)")
        library = admin_database.skill_library(self.path)["records"]
        unverified = next(row for row in library if row["kind"] == "special" and row["param"]["em_geo"] == 100)
        with self.assertRaisesRegex(ValueError, "unverified"):
            admin_database.copy_skill(self.path, 99996, "special", unverified["id"], unverified["revision"])
        copied = next(row for row in admin_database.skill_library(self.path)["records"] if row["id"] == 99998)
        self.assertEqual(copied["param"], source["param"])
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.delete_skill(self.path, 99998, "skill", "stale")
        detail = admin_database.character_detail(self.path, 1)
        linked_id = detail["skill_ids"]["em_cnat"]
        linked = next(row for row in library if row["id"] == linked_id)
        with self.assertRaisesRegex(ValueError, "referenced"):
            admin_database.delete_skill(self.path, linked_id, linked["kind"], linked["revision"])
        database.player.create_save(self.path, "player", 1)
        catalog = character_definitions.load(self.path)
        character_inventory.initialize_starter_inventory(
            self.path, "player", character_definitions.stock_character(catalog, 1))
        with self.assertRaisesRegex(ValueError, "player data"):
            admin_database.delete_skill(self.path, 99998, "skill", copied["revision"])
        database.player.delete_save(self.path, "player")
        admin_database.delete_skill(self.path, 99998, "skill", copied["revision"])
        special_copy = next(row for row in admin_database.skill_library(self.path)["records"] if row["id"] == 99997)
        admin_database.delete_skill(self.path, 99997, "special", special_copy["revision"])
        self.assertFalse(any(row["id"] == 99998 for row in admin_database.skill_library(self.path)["records"]))

    def test_skill_text_updates_copy_revision(self):
        source = next(row for row in admin_database.skill_library(self.path)["records"]
                      if row["kind"] == "skill" and row["param"]["em_cnattypeid"] in (56, 57))
        _, revision = admin_database.update_skill_text(
            self.path, source["id"], source["kind"], "New name", source["description"],
            {"name": source["name"], "description": source["description"]})
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.copy_skill(self.path, 99998, "skill", source["id"], source["revision"])
        admin_database.copy_skill(self.path, 99998, "skill", source["id"], revision)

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
