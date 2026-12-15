import copy
import base64
import io
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import urlencode

import app
import character_collection
import character_definitions as definitions
import character_detail
import character_inventory
import commander_state
import home_state
import database
import gacha
import generate_character_catalog
import main as server_main
import numeric_rules
import recovery
import service
import tutorial_catalog
import tutorial_fixture
import wire_protocol


def definition(character_id=41, model_id=17, collection_no=3):
    """Deliberate test identities, never shipped character data."""
    param = {key: 0 for key in definitions.PARAM_IDENTIFIERS}
    param.update({"em_id": character_id, "model_id": model_id, "rarity_id": 2, "em_maxlv": 50,
                  "em_name": "Test character", "em_race_name": "", "has_description": False})
    for key in definitions.PARAM_INTS | definitions.PARAM_LONGS:
        param[key] = 100
    for key in definitions.PARAM_DOUBLES:
        param[key] = 100.0
    param["em_spat"] = {key: 0 for key in character_detail.SPECIAL_INTS}
    param["em_spat"].update({key: "" for key in character_detail.SPECIAL_STRINGS})
    for key in definitions.SKILLS:
        param[key] = {field: 0 for field in definitions.SKILL_IDENTIFIERS}
        param[key].update({field: "" for field in character_detail.SKILL_STRINGS})
        param[key].update({field: 100 for field in character_detail.SKILL_INTS
                           - definitions.SKILL_IDENTIFIERS})
        param[key].update({field: 100.0 for field in character_detail.SKILL_NUMBERS})
    return {"id": character_id, "name": "Test character", "model_id": model_id,
            "rarity": 2, "collection_no": collection_no, "param": param, "awake_model_id": 0}


def records(rows):
    identities, parameters, skills, effects, stars, collections = [], [], [], [], [], []
    for index, row in enumerate(rows):
        row = copy.deepcopy(row)
        param = row.pop("param")
        collection_no = row.pop("collection_no")
        ids = {}
        for offset, field in enumerate(("em_spat", *definitions.SKILLS)):
            skill_id = index * 10 + offset
            data = param.pop(field)
            kind = "special" if field == "em_spat" else "skill"
            name, desc = (("em_spatname", "em_spatinst") if kind == "special"
                          else ("em_cnatname", "em_cnatinst"))
            skills.append({"id": skill_id, "kind": kind, "name": data.pop(name),
                           "description": data.pop(desc), "effect_id": skill_id})
            effects.append({"id": skill_id, "kind": kind, "param": data})
            ids[field] = skill_id
        identities.append(row)
        parameters.append({"id": row["id"], "param": param, "skill_ids": ids,
                           "awake_param": {"hp_up": 100, "atk_up": 100, "rec_up": 100,
                                           "sp_up": 100, "lv": 1, "lv_max": False,
                                           "cost": 100, "sell": 100,
                                           "awake_model_id": row["awake_model_id"]}})
        collections.append({"id": row["id"], "collection_no": collection_no})
        if not any(star["rarity_id"] == row["rarity"] for star in stars):
            stars.append({"rarity_id": row["rarity"], "star_level": 3})
    return identities, parameters, skills, effects, stars, collections


def parse_rows(rows):
    return definitions.parse(*records(rows))


def catalog():
    return parse_rows([definition(), definition(73, 28, 1), definition(89, 52, 2)])


def tutorial_rows():
    return [{"selection": selection, "character_id": character_id, "stories": [{
        "adv_part_id": 6, "area_id": -1,
        "response": {"top_event_id": 11 + selection, "start_event_id": 21 + selection,
                     "end_event_id": 31 + selection, "home_event_id": 41 + selection,
                     "area_id": -1, "advPartId": 6},
    }]} for selection, character_id in enumerate((41, 73, 89))]


class LegacyCharacterProjectionTests(unittest.TestCase):
    def setUp(self):
        row = definition(1, 1, 1)
        row["param"]["em_spat"]["em_spatname"] = "Special one"
        row["param"]["em_cnat"]["em_cnatname"] = "Skill one"
        row["param"]["em_cnat2"]["em_cnatname"] = "Skill two"
        self.catalog = parse_rows([row, definition(2, 2, 2)])
        self.character = tutorial_fixture.build_tutorial_battle(1)["friendChara"]
        self.character.update({"serial_no": 0, "exp": 13, "lv": 7, "favorites": 1,
                               "grace": [{"id": 8}], "skill": [{"id": 9}]})
        self.character["param"]["em_hpmini"] = 321
        self.transaction = mock.Mock()
        self.transaction.save_exists.return_value = True
        self.transaction.selected_formation.return_value = (0,)

    def read(self, character=None, catalog=None, row_id=1, serial_no=0):
        stored = self.character if character is None else character
        data = json.dumps(stored)
        self.transaction.formation_data.return_value = [(0, 0, row_id, serial_no, data)]
        self.transaction.character_stock.return_value = [(data, row_id, serial_no)]
        with mock.patch.object(database, "character_inventory_transaction") as context:
            context.return_value.__enter__.return_value = self.transaction
            equipment = character_inventory.equip_data(mock.sentinel.db, "user", catalog)
            stock = character_inventory.stock(mock.sentinel.db, "user", catalog)
        return equipment["equipData"]["tbl_list"][0]["charaList"][0], stock["stock_array"][0]

    def test_exact_missing_skills_are_projected_consistently_without_changing_saved_data(self):
        original = copy.deepcopy(self.character)
        self.assertEqual([issue["field"] for issue in character_inventory._clone_issues(original)],
                         ["param.em_spat", "param.em_cnat", "param.em_cnat2"])
        formation, stock = self.read(catalog=self.catalog)
        self.assertEqual(formation, stock)
        self.assertEqual(self.character, original)
        for key in ("em_spat", *definitions.SKILLS):
            self.assertEqual(formation["param"][key], self.catalog[1]["param"][key])
        for key, value in original.items():
            if key != "param":
                self.assertEqual(formation[key], value)
        for key, value in original["param"].items():
            self.assertEqual(formation["param"][key], value)
        self.assertEqual(formation["param"]["em_spat"]["em_spatname"], "Special one")
        self.assertEqual(formation["param"]["em_cnat"]["em_cnatname"], "Skill one")
        self.assertEqual(self.read(catalog=self.catalog)[0], formation)
        self.assertEqual(self.read(character=formation, catalog=self.catalog)[0], formation)
        self.transaction.add_character.assert_not_called()
        self.transaction.commit.assert_not_called()

    def test_missing_or_conflicting_definition_and_identity_remain_explicit_failures(self):
        for case in ("none", "wrong_id", "row_id", "serial", "model", "rarity", "wrong_type"):
            character = copy.deepcopy(self.character)
            catalog = self.catalog
            row_id, serial_no = 1, 0
            if case == "none":
                catalog = None
            elif case == "wrong_id":
                catalog = {2: self.catalog[2]}
            elif case == "row_id":
                row_id = 2
            elif case == "serial":
                serial_no = 9
            elif case == "model":
                character["param"]["model_id"] = 2
            elif case == "rarity":
                character["param"]["rarity_id"] = 999
            else:
                character["param"]["em_spat"] = None
            with self.subTest(case=case), self.assertRaises(character_inventory.FormationUnavailable) as caught:
                self.read(character, catalog, row_id, serial_no)
            self.assertEqual(caught.exception.reason, "formation_character_not_cloneable")
            self.assertTrue(caught.exception.diagnostics["issues"])

    def test_existing_skill_snapshot_is_resolved_against_current_character_definition(self):
        complete = definitions.stock_character(self.catalog, 1)
        complete["param"]["em_cnat"]["em_cnatname"] = "Outdated"
        complete["lv"], complete["exp"] = 9, 123
        original = copy.deepcopy(complete)
        formation, stock = self.read(complete, self.catalog)
        self.assertEqual(formation, stock)
        self.assertEqual(formation["param"]["em_cnat"]["em_cnatname"], "Skill one")
        self.assertEqual((formation["lv"], formation["exp"]), (9, 123))
        self.assertEqual(complete, original)

    def test_invalid_skill_reference_cannot_form_a_catalog(self):
        documents = records([definition(1, 1, 1)])
        documents[1][0]["skill_ids"]["em_cnat"] = 999
        with self.assertRaisesRegex(ValueError, "character_id=1 field=em_cnat skill_id=999"):
            definitions.parse(*documents)
        documents = records([definition(1, 1, 1)])
        documents[2][1]["effect_id"] = 998
        with self.assertRaisesRegex(ValueError, "skill_id=1 effect_id=998"):
            definitions.parse(*documents)
        documents = records([definition(1, 1, 1)])
        documents[1][0]["skill_ids"]["em_spat"] = 1
        with self.assertRaisesRegex(ValueError, "kind mismatch: character_id=1 field=em_spat skill_id=1"):
            definitions.parse(*documents)

    def test_logged_character_one_failure_is_fixed_by_shipped_definitions_without_writes(self):
        original = copy.deepcopy(self.character)
        with self.assertRaises(character_inventory.FormationUnavailable) as caught:
            self.read()
        details = caught.exception.diagnostics
        self.assertEqual(caught.exception.reason, "formation_character_not_cloneable")
        self.assertEqual(details["projection_failure"], "complete_character_definition_unavailable")
        self.assertEqual((details["selected_table_id"], details["table_id"], details["slot_position"],
                          details["char_id"], details["serial_no"]), (0, 0, 0, 1, 0))
        self.assertEqual(details["instance_identity"], {"char_id": 1, "serial_no": 0})
        self.assertEqual(details["definition_identity"], {"em_id": 1, "model_id": 1})
        self.assertEqual([(issue["field"], issue["actual"]) for issue in details["issues"]],
                         [("param.em_spat", "missing"), ("param.em_cnat", "missing"),
                          ("param.em_cnat2", "missing")])
        bundled = service.load_character_catalog(definitions.DEFAULT_CATALOG)
        formation, stock = self.read(catalog=bundled)
        self.assertEqual(formation, stock)
        for key, value in original.items():
            if key != "param":
                self.assertEqual(formation[key], value)
        for key, value in original["param"].items():
            self.assertEqual(formation["param"][key], value)
        for field in ("em_spat", *definitions.SKILLS):
            self.assertEqual(formation["param"][field], bundled[1]["param"][field])
            self.assertTrue(formation["param"][field])
        self.assertEqual(self.character, original)
        self.transaction.add_character.assert_not_called()
        self.transaction.commit.assert_not_called()
        for replacement in ({}, {2: self.catalog[2]}):
            with self.subTest(catalog=list(replacement)), self.assertRaises(
                    character_inventory.FormationUnavailable) as caught:
                self.read(catalog=replacement)
            self.assertEqual(caught.exception.diagnostics["projection_failure"],
                             "complete_character_definition_unavailable")
        mismatched = copy.deepcopy(original)
        mismatched["param"]["model_id"] = 2
        with self.assertRaises(character_inventory.FormationUnavailable) as caught:
            self.read(mismatched, bundled)
        self.assertEqual(caught.exception.diagnostics["projection_failure"],
                         "character_identity_or_definition_mismatch")


class ProvisionalCharacterCatalogTests(unittest.TestCase):
    def test_load_reports_referenced_known_placeholders_without_claiming_other_entries(self):
        documents = list(records([definition(), definition(73, 28, 1)]))
        documents[2][0].update(name="Default special", description="Default special attack.")
        with (mock.patch.object(definitions, "read_records", return_value=documents),
              self.assertLogs(level="WARNING") as logs):
            catalog = definitions.load("catalog")
        self.assertEqual(len(catalog), 2)
        self.assertIn("characters=1", logs.output[0])
        self.assertIn("not original skills or mappings", logs.output[0])
        self.assertIn("Other entries are not verified", logs.output[0])

        documents[1][0]["skill_ids"]["em_spat"] = documents[1][1]["skill_ids"]["em_spat"]
        with (mock.patch.object(definitions, "read_records", return_value=documents),
              self.assertNoLogs(level="WARNING")):
            definitions.load("catalog")

    def test_launcher_loads_bundled_defaults_or_explicit_catalog_without_starting_a_server(self):
        explicit = catalog()
        for configured in (None, "explicit-definitions"):
            with tempfile.TemporaryDirectory() as directory:
                original_loader = service.load_character_catalog
                with (mock.patch.object(server_main.app, "AccountServer") as create,
                      mock.patch.object(server_main.logging, "basicConfig"),
                      mock.patch.object(server_main.logging, "getLogger"),
                      mock.patch.object(service, "load_character_catalog",
                                        side_effect=(original_loader if configured is None
                                                     else lambda path: explicit)) as load):
                    server_main.main(directory, character_catalog_path=configured)
                load.assert_called_once_with(
                    definitions.DEFAULT_CATALOG if configured is None else configured)
                loaded = create.call_args.kwargs["character_catalog"]
                expected = (set(json.loads((definitions.DEFAULT_CATALOG / "model_ids.json")
                                          .read_text(encoding="ascii"))) if configured is None
                            else {41, 73, 89})
                self.assertEqual(set(loaded), expected)
                character_inventory._encode_character(
                    definitions.stock_character(loaded, next(iter(loaded))))

    def test_bundled_catalog_exactly_covers_local_resource_id_convention(self):
        models = json.loads((definitions.DEFAULT_CATALOG / "model_ids.json").read_text(encoding="ascii"))
        self.assertEqual(len(models), len(set(models)))
        catalog = definitions.load(definitions.DEFAULT_CATALOG)
        self.assertEqual({key: row["model_id"] for key, row in catalog.items()},
                         {model: model for model in models})
        self.assertEqual({path.stem for path in (definitions.DEFAULT_CATALOG / "characters").glob("*.json")},
                         {str(model) for model in models})
        for character_id, row in catalog.items():
            with self.subTest(character_id=character_id):
                character = definitions.stock_character(catalog, character_id)
                character_inventory._encode_character(character)
                status = {field: row["param"][field] for field in character_detail.STATUS_FIELDS}
                character_detail.status({"em_id": character_id}, {character_id: {"status": status}})
                for field in ("em_spat", *definitions.SKILLS):
                    self.assertTrue(character["param"][field])
        for unknown in (0, 2 ** 31 - 1):
            with self.subTest(unknown=unknown), self.assertRaises(LookupError):
                definitions.stock_character(catalog, unknown)

    def test_all_supplied_identities_generate_independently_editable_complete_records(self):
        identities = [
            {"id": 41, "name": "Test 41", "model_id": 17, "rarity": 2},
            {"id": 89, "name": "Test 89", "model_id": 52, "rarity": 5},
        ]
        original = copy.deepcopy(identities)
        with tempfile.TemporaryDirectory() as directory:
            source = os.path.join(directory, "identities.json")
            output = os.path.join(directory, "generated")
            with open(source, "w", encoding="utf-8") as file:
                json.dump(identities, file)
            catalog = generate_character_catalog.generate(source, output)
            self.assertEqual({path.name for path in Path(output).iterdir()},
                             {*definitions.LIBRARY_FILES, "characters"})
            with self.assertLogs(level="WARNING") as logs:
                legacy = service.load_character_catalog(source)
            self.assertIn("provisional", logs.output[0])
            self.assertEqual(legacy, catalog)
            self.assertEqual(set(catalog), {41, 89})
            for row in identities:
                character = definitions.stock_character(catalog, row["id"])
                self.assertEqual((character["param"]["em_name"], character["param"]["model_id"]),
                                 (row["name"], row["model_id"]))
                character_inventory._encode_character(character)
            documents = definitions.read_records(output)
            self.assertEqual([row["id"] for row in documents[0]], [41, 89])
            self.assertEqual([row["id"] for row in documents[1]], [41, 89])
            self.assertEqual([row["id"] for row in documents[5]], [41, 89])
            for document in documents[1]:
                self.assertEqual(document["skill_ids"],
                                 {"em_spat": 1, **{field: 2 for field in definitions.SKILLS}})
                self.assertFalse(set(document["param"]) & {"em_spat", *definitions.SKILLS})
            documents[2].append({**documents[2][1], "id": 99, "name": "Test-specific skill"})
            documents[1][1]["skill_ids"]["em_cnat"] = 99
            documents[1][1]["param"]["em_atmini"] = 140
            edited = definitions.parse(*documents)
            self.assertEqual(edited[89]["param"]["em_cnat"]["em_cnatname"], "Test-specific skill")
            self.assertEqual(edited[41]["param"]["em_cnat"]["em_cnatname"], "Default skill")
            self.assertEqual(edited[41]["param"]["em_atmini"], 100)
            self.assertEqual(edited[89]["param"]["em_atmini"], 140)
            documents[1][1]["skill_ids"]["em_cnat"] = 998
            with self.assertRaisesRegex(ValueError, "character_id=89 field=em_cnat skill_id=998"):
                definitions.parse(*documents)
            before = (Path(output) / "characters" / "41.json").read_bytes()
            with self.assertRaises(FileExistsError):
                generate_character_catalog.generate(source, output)
            self.assertEqual((Path(output) / "characters" / "41.json").read_bytes(), before)
            self.assertEqual(identities, original)
            with open(source, "w", encoding="utf-8") as file:
                json.dump([identities[0], identities[0]], file)
            rejected = os.path.join(directory, "rejected")
            with self.assertRaisesRegex(ValueError, "invalid character definition"):
                generate_character_catalog.generate(source, rejected)
            self.assertFalse(os.path.exists(rejected))


class CharacterDefinitionTests(unittest.TestCase):
    def test_character_list_uses_character_id_not_collection_or_model_id(self):
        characters = parse_rows([definition(41, 17, 3), definition(73, 28, 1)])
        self.assertEqual(service.character_list({"chara_id_list": "[73,41,73]"}, characters), {
            "nameList": ["Test character"] * 3,
            "modelIdList": [28, 17, 28],
            "rarityList": [2, 2, 2],
        })
        for identifier in (1, 3, 17, 28):
            with self.subTest(identifier=identifier), self.assertRaisesRegex(
                    LookupError, f"chara_id={identifier}$"):
                service.character_list({"chara_id_list": json.dumps([identifier])}, characters)

    def test_story_character_does_not_override_explicit_catalog(self):
        characters = {32000: {"name": "Explicit", "model_id": 28, "rarity": 2}}
        self.assertEqual(service.character_list(
            {"chara_id_list": "[32000]"}, characters, story_characters=service.load_story_character()),
            {"nameList": ["Explicit"], "modelIdList": [28], "rarityList": [2]})

    def test_story_character_rejects_model_not_in_resource_manifest(self):
        original_read = Path.read_text

        def read(path, *args, **kwargs):
            if path.name == "32000.json":
                return json.dumps({"id": 32000, "name": "NPC", "model_id": 2147483647, "rarity": 0})
            return original_read(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", autospec=True, side_effect=read):
            with self.assertRaisesRegex(ValueError, "invalid story character definition"):
                service.load_story_character()

    def test_shared_skill_validation_does_not_repeat_for_each_character(self):
        one = records([definition()])
        two = copy.deepcopy(one)
        extra = records([definition(73, 28, 1)])
        for index in (0, 1, 5):
            two[index].extend(extra[index])
        two[1][1]["skill_ids"] = copy.deepcopy(one[1][0]["skill_ids"])
        with mock.patch.object(character_detail, "_parameters", wraps=character_detail._parameters) as validate:
            definitions.parse(*one)
            one_count = validate.call_count
            validate.reset_mock()
            catalog = definitions.parse(*two)
            self.assertEqual(validate.call_count, one_count)
        original = copy.deepcopy(catalog[73])
        catalog[41]["param"]["em_cnat"]["em_cnat_red"] = 999.0
        self.assertEqual(catalog[73], original)

    def test_catalog_timing_is_aggregated_and_file_edits_remain_visible(self):
        identities = [{"id": 41, "name": "Test 41", "model_id": 17, "rarity": 2}]
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "identities.json"
            source.write_text(json.dumps(identities), encoding="utf-8")
            output = Path(directory) / "catalog"
            generate_character_catalog.generate(source, output)
            with self.assertLogs(level="INFO") as logs:
                first = definitions.load(output)
            self.assertEqual(len(logs.records), 1)
            self.assertRegex(logs.records[0].getMessage(),
                             r"phase=character_catalog_detail files=4 "
                             r"file_read_seconds=\d+\.\d{3} json_decode_seconds=\d+\.\d{3} "
                             r"read_records_seconds=\d+\.\d{3} validation_seconds=\d+\.\d{3}")
            path = output / "characters" / "41.json"
            record = json.loads(path.read_text(encoding="utf-8"))
            record["parameters"]["param"]["em_atmini"] += 1
            path.write_text(json.dumps(record), encoding="utf-8")
            second = definitions.load(output)
            self.assertEqual(second[41]["param"]["em_atmini"],
                             first[41]["param"]["em_atmini"] + 1)

    def test_shared_skill_references_stay_independent_from_records_and_other_characters(self):
        documents = records([definition(), definition(73, 28, 1)])
        shared = documents[1][0]["skill_ids"]
        documents[1][1]["skill_ids"] = dict(shared)
        shared["em_cnat2"] = shared["em_cnat"]
        documents[1][1]["skill_ids"]["em_cnat2"] = shared["em_cnat"]
        before = copy.deepcopy(documents)
        first = definitions.parse(*documents)
        expected = copy.deepcopy(first)
        self.assertEqual(documents, before)
        first[41]["param"]["em_cnat"]["em_cnat_red"] = 999.0
        first[41]["param"]["em_spat"]["em_geo"] = 999
        first[41]["awake_param"]["hp_up"] = 999
        self.assertEqual(first[41]["param"]["em_cnat2"], expected[41]["param"]["em_cnat2"])
        self.assertEqual(first[73], expected[73])
        self.assertEqual(documents, before)
        self.assertEqual(definitions.parse(*documents), expected)

    def test_complete_parameters_preserve_types_and_editable_values(self):
        row = definition()
        row["param"]["em_hpmini"] = 2 ** 32
        parsed = parse_rows([row])[41]
        param = parsed["param"]
        self.assertEqual(param["em_hpmini"], 2 ** 32)
        self.assertEqual(param["em_id"], 41)
        self.assertEqual(param["model_id"], 17)
        self.assertEqual(param["em_atmini"], 100)
        self.assertEqual(param["em_maxlv"], 50)
        self.assertIs(type(param["em_hprate"]), float)
        self.assertIs(type(param["em_cnat"]["em_cnat_pink"]), int)
        self.assertEqual(set(param), definitions.PARAM_IDENTIFIERS | definitions.PARAM_INTS
                         | definitions.PARAM_LONGS | definitions.PARAM_DOUBLES
                         | definitions.PARAM_STRINGS | {"has_description", "em_spat", *definitions.SKILLS})
        self.assertEqual(parsed["star_level"], 3)
        character = definitions.stock_character({41: parsed}, 41)
        self.assertEqual((character["lv"], character["exp"], character["grace"], character["skill"]),
                         (1, 0, [], []))
        character["param"]["em_cnat"]["em_cnat_pink"] = 1
        self.assertEqual(param["em_cnat"]["em_cnat_pink"], 100)
        changed = definition()
        changed["param"]["em_atmini"] = 120
        changed["param"]["em_cnat"]["em_cnat_red"] = 130.0
        instance = definitions.stock_character(parse_rows([changed]), 41)
        self.assertEqual((instance["param"]["em_atmini"], instance["param"]["em_cnat"]["em_cnat_red"]),
                         (120, 130.0))

    def test_incomplete_conflicting_or_invalid_identity_is_rejected(self):
        for change in ("missing", "conflicting", "boolean", "fraction", "nan", "duplicate"):
            row = definition()
            rows = [row]
            if change == "missing":
                del row["param"]["book_no"]
            elif change == "conflicting":
                row["param"]["model_id"] = 4
            elif change == "boolean":
                row["id"] = True
            elif change == "fraction":
                row["param"]["em_cnat"]["em_cnat_pink"] = 100.0
            elif change == "nan":
                row["param"]["em_hprate"] = float("nan")
            else:
                rows.append(definition(2, 8, row["collection_no"]))
            with self.subTest(change=change), self.assertRaises(ValueError):
                parse_rows(rows)
        with self.assertRaises(LookupError):
            definitions.stock_character(catalog(), 1)
        with self.assertRaises(ValueError):
            definitions.parse([], [], [], [], [], [])

    def test_separate_files_require_verified_associations(self):
        documents = records([definition(), definition(73, 28, 1)])
        documents[2][1]["name"] = "First skill"
        documents[3][1]["param"]["em_cnat_red"] = 130.0
        documents[2][6]["name"] = "Second skill"
        documents[3][6]["param"]["em_cnat_red"] = 170.0
        names = ("characters.json", "character_parameters.json", "skills.json",
                 "skill_effects.json", "stars.json", "collections.json")
        with tempfile.TemporaryDirectory() as directory:
            for name, document in zip(names, documents):
                with open(os.path.join(directory, name), "w", encoding="utf-8") as file:
                    json.dump(document, file)
            actual = service.load_character_catalog(directory)
            self.assertEqual(actual[41]["param"]["em_cnat"]["em_cnatname"], "First skill")
            self.assertEqual(actual[41]["param"]["em_cnat"]["em_cnat_red"], 130.0)
            self.assertEqual(actual[73]["param"]["em_cnat"]["em_cnatname"], "Second skill")
            self.assertEqual(actual[73]["param"]["em_cnat"]["em_cnat_red"], 170.0)
            documents[2][1]["effect_id"] = 99999
            with open(os.path.join(directory, "skills.json"), "w", encoding="utf-8") as file:
                json.dump(documents[2], file)
            with self.assertRaises(ValueError):
                service.load_character_catalog(directory)

    def test_collection_shows_unowned_without_granting_or_inventing_ids(self):
        characters = catalog()
        owned = definitions.stock_character(characters, 41)
        stock = {"stock_array": [owned]}
        before = copy.deepcopy(stock)
        result = character_collection.from_stock(
            stock, characters, ["/~app03/AssetBundles/v63000/Android/UI/"
                                "img_character/texture_char/No_999.assetbundle"], show_all=True)
        entries = result["chara_array"]
        self.assertEqual([item["collection_no"] for item in entries], [1, 2, 3])
        self.assertEqual([item["param"]["em_id"] for item in entries], [73, 89, 41])
        self.assertEqual([item["param"]["model_id"] for item in entries], [28, 52, 17])
        self.assertEqual([item["got_flag"] for item in entries], [False, False, True])
        self.assertTrue(all(item["find_flag"] for item in entries))
        entries[-1]["param"]["model_id"] = 0
        self.assertEqual(characters[41]["param"]["model_id"], 17)
        self.assertEqual(stock, before)
        view = character_collection.detail_stock(stock, characters, (), 73)
        self.assertEqual(view["stock_array"][-1]["param"]["em_id"], 73)
        self.assertEqual(stock, before)
        with self.assertRaises(LookupError):
            character_collection.from_stock(stock)
        with self.assertRaises(LookupError):
            character_collection.from_stock(stock, {73: characters[73]})


class TutorialAcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = os.path.join(self.temp.name, "test.sqlite")
        database.initialize_saves(self.db)
        character_inventory.initialize(self.db)
        self.characters = catalog()
        path = os.path.join(self.temp.name, "tutorial.json")
        with open(path, "w", encoding="utf-8") as stream:
            json.dump(tutorial_rows(), stream)
        self.tutorials = tutorial_catalog.load(path, self.characters)

    def create(self, user_id, selection):
        with mock.patch.object(recovery.server_clock, "unix_seconds", return_value=100):
            return service.save_request(self.db, service.SAVE_CREATE_PATH, {
                "user_id": user_id, "character_id": selection, "inviteCode": "",
            }, self.characters, self.tutorials)

    @staticmethod
    def payload(user_id):
        return {"user_id": user_id, "session_id": "test", "device_id": "test",
                "cam_mode": False, "adv_part_id": 6, "area_id": -1}

    def test_mypage_handler_accepts_legacy_formation_with_matching_catalog(self):
        self.create("user", 0)
        saved = character_inventory.stock(self.db, "user")["stock_array"][0]
        for field in ("em_spat", "em_cnat", "em_cnat2"):
            del saved["param"][field]
        encoded = json.dumps(saved)
        handler = object.__new__(app.AccountHandler)
        handler.path = service.MY_PAGE_PATH
        handler.headers = Message()
        handler.headers["Content-Length"] = "4"
        handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
        handler.request_body = b"body"
        handler.server = SimpleNamespace(db=self.db, original_config=(None, None, None),
                                         character_catalog=self.characters)
        handler.signed_protocol_available = mock.Mock(return_value=True)
        handler.respond = mock.Mock()
        handler.original_response = mock.Mock()
        with (mock.patch.object(database.CharacterInventoryTransaction, "formation_data",
                                return_value=[(0, 0, 41, 0, encoded)]),
              mock.patch.object(app.wire_protocol, "decode_signed_form", return_value=self.payload("user")),
              mock.patch.object(service, "response", return_value=b"response") as response,
              mock.patch.object(home_state.server_clock, "unix_seconds", return_value=100)):
            handler.signed_protocol_post()
        handler.respond.assert_not_called()
        handler.original_response.assert_called_once_with(b"response")
        self.assertEqual(response.call_args.args[1]["user_status"]["chara_id"], 41)
        self.assertEqual(character_inventory.stock(self.db, "user")["stock_array"][0]["char_id"], 41)

    def test_logged_character_one_mypage_409_then_success_with_bundled_catalog(self):
        self.characters = definitions.load(definitions.DEFAULT_CATALOG)
        self.tutorials[0]["character_id"] = 1
        self.create("user", 0)
        legacy = tutorial_fixture.build_tutorial_battle(1)["friendChara"]
        legacy.update({"serial_no": 0, "lv": 7, "exp": 13, "favorites": 1})
        encoded = json.dumps(legacy)
        handler = object.__new__(app.AccountHandler)
        handler.path = service.MY_PAGE_PATH
        handler.headers = Message()
        handler.headers["Content-Length"] = "4"
        handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
        handler.request_body = b"body"
        handler.server = SimpleNamespace(db=self.db, original_config=(None, None, None),
                                         character_catalog=None)
        handler.signed_protocol_available = mock.Mock(return_value=True)
        handler.send_response = mock.Mock()
        handler.send_header = mock.Mock()
        handler.end_headers = mock.Mock()
        handler.wfile = io.BytesIO()
        handler.respond = mock.Mock(wraps=handler.respond)
        handler.original_response = mock.Mock()
        with (mock.patch.object(database.CharacterInventoryTransaction, "formation_data",
                                return_value=[(0, 0, 1, 0, encoded)]),
              mock.patch.object(app.wire_protocol, "decode_signed_form", return_value=self.payload("user")),
              mock.patch.object(service, "response", return_value=b"response") as response,
              mock.patch.object(home_state.server_clock, "unix_seconds", return_value=100)):
            with self.assertLogs(level="WARNING") as logs:
                handler.signed_protocol_post()
            handler.respond.assert_called_once_with(409, {"error": "persisted home state unavailable"})
            details = json.loads(logs.output[0].split("details=", 1)[1])["formation"]
            self.assertEqual(details["projection_failure"], "complete_character_definition_unavailable")
            self.assertEqual([issue["field"] for issue in details["issues"]],
                             ["param.em_spat", "param.em_cnat", "param.em_cnat2"])
            handler.respond.reset_mock()
            handler.server.character_catalog = self.characters
            with self.assertNoLogs(level="WARNING"):
                handler.signed_protocol_post()
        handler.respond.assert_not_called()
        handler.original_response.assert_called_once_with(b"response")
        self.assertEqual(response.call_args.args[1]["user_status"]["chara_id"], 1)
        self.assertEqual(json.dumps(legacy), encoded)

    def test_legacy_starter_draw_resolves_skills_from_catalog(self):
        self.create("user", 0)
        gacha.initialize(self.db)
        starter = character_inventory.stock(self.db, "user")["stock_array"][0]
        for field in ("em_spat", "em_cnat", "em_cnat2"):
            del starter["param"][field]
        with mock.patch.object(database.GachaTransaction, "first_owned_character",
                               return_value=(0, json.dumps(starter))):
            drawn = gacha.draw(self.db, "user", 1, catalog=self.characters)[0]
        self.assertEqual(drawn["param"]["em_cnat"], self.characters[41]["param"]["em_cnat"])
        self.assertEqual(drawn["serial_no"], 1)

    def test_selection_is_not_identity_and_accounts_are_isolated(self):
        for selection, character_id in enumerate((41, 73, 89)):
            user = str(selection)
            self.assertEqual(self.create(user, selection), {})
            self.assertEqual(database.starter_selection(self.db, user), selection)
            self.assertEqual(database.tutorial_character(self.db, user), character_id)
            with database.inventory_transaction(self.db) as transaction:
                self.assertEqual(transaction.commander_experience(user), 0)
                self.assertEqual(transaction.wallet_balance(user), (1000, 100))
            self.assertEqual(character_inventory.count(self.db, user), {"num": 1})
            self.assertEqual(service.tutorial_battle(self.db, self.payload(user), self.characters)["chara_id"],
                             character_id)
            story = service.tutorial_story(self.db, self.payload(user), self.tutorials)
            self.assertEqual(story["start_event_id"], 21 + selection)
        self.assertEqual(character_inventory.stock(self.db, "0")["stock_array"][0]["char_id"], 41)

    def test_retries_and_races_grant_once_and_different_selection_conflicts(self):
        with ThreadPoolExecutor(max_workers=4) as executor:
            self.assertEqual(list(executor.map(lambda _: self.create("user", 2), range(8))), [{}] * 8)
        self.assertEqual(character_inventory.count(self.db, "user"), {"num": 1})
        with self.assertRaises(character_inventory.InventoryConflict):
            self.create("user", 1)
        self.assertEqual(database.tutorial_character(self.db, "user"), 89)
        self.assertTrue(database.delete_save(self.db, "user"))
        self.assertIsNone(database.starter_selection(self.db, "user"))
        self.create("user", 1)
        self.assertEqual(database.tutorial_character(self.db, "user"), 73)

    def test_failed_acquisition_rolls_back_save_selection_stock_and_formation(self):
        with mock.patch.object(database.CharacterInventoryTransaction, "initialize_starter_formation",
                               side_effect=RuntimeError("test interruption")):
            with self.assertRaises(RuntimeError):
                self.create("user", 0)
        self.assertFalse(database.save_exists(self.db, "user"))
        self.assertIsNone(database.starter_selection(self.db, "user"))
        with database.commander_transaction(self.db) as transaction:
            self.assertIsNone(transaction.commander_experience("user"))
            self.assertIsNone(transaction.wallet_balance("user"))
            self.assertIsNone(transaction.read("user"))
            self.assertIsNone(transaction.home_settings("user"))
        self.create("user", 0)
        self.assertEqual(character_inventory.count(self.db, "user"), {"num": 1})

    def test_new_save_uses_configured_resources_and_home_reads_saved_name_and_model(self):
        self.create("user", 0)
        self.create("other", 1)
        resource_rules = numeric_rules.load_recovery_rules()
        with database.commander_transaction(self.db) as transaction:
            saved = transaction.read("user")
            self.assertEqual((saved[0], saved[1], saved[2], saved[3]),
                             (resource_rules["initial_stamina"], 100, resource_rules["initial_bp"], 100))
        economy = numeric_rules.load_economy_rewards()
        self.assertEqual(home_state.menu(self.db, "user", economy)["name"], "Player")
        settings = {**numeric_rules.load_home_menu()["initial_settings"], "bgno": 7}
        home_state.save_settings(self.db, "user", "Chosen name", settings)
        self.create("user", 0)
        menu = home_state.menu(self.db, "user", economy)
        self.assertEqual((menu["name"], menu["bgno"], menu["btn"], menu["dscr"]),
                         ("Chosen name", 7, [], []))
        self.assertEqual(menu["pp"][0]["iImageNo"], self.characters[41]["param"]["model_id"])
        self.assertEqual([slot["iImageNo"] for slot in menu["pp"][1:]], [-1] * 4)
        adjusted = {"restaurant": {"gauge_thresholds": [90, 70, 50, 30, 10, 0]}}
        self.assertEqual(home_state.menu(self.db, "user", adjusted)["gauge_red_white_limit"], 90)
        self.assertEqual(home_state.menu(self.db, "other", economy)["name"], "Player")
        commander_rules = numeric_rules.load_commander_progression()
        home_state.consume_tutorial_bp(self.db, "user", commander_rules, resource_rules, now=100)
        self.create("user", 0)
        self.assertEqual(home_state.project(
            self.db, "user", commander_rules, resource_rules, now=100)["user_status"]["bp"], 2)

    def test_new_save_uses_editable_initial_display_name(self):
        rules = {**numeric_rules.load_home_menu(), "initial_display_name": "Configured name"}
        with mock.patch.object(numeric_rules, "load_home_menu", return_value=rules):
            self.create("user", 0)
        with database.commander_transaction(self.db) as transaction:
            self.assertEqual(transaction.home_settings("user")[0], "Configured name")

    def test_home_initializes_only_null_name_from_editable_rules_and_reads_it_back(self):
        self.create("user", 0)
        with database.commander_transaction(self.db) as transaction:
            old = transaction.home_settings("user")
            transaction.update_home_settings("user", None, *old[1:])
        rules = {**numeric_rules.load_home_menu(), "initial_display_name": "Configured name"}
        economy = numeric_rules.load_economy_rewards()
        with mock.patch.object(numeric_rules, "load_home_menu", return_value=rules):
            self.assertEqual(home_state.menu(self.db, "user", economy)["name"], "Configured name")
        with database.commander_transaction(self.db) as transaction:
            self.assertEqual(transaction.home_settings("user"), ("Configured name", *old[1:]))
        with mock.patch.object(database.CommanderTransaction, "initialize_home_display_name",
                               side_effect=AssertionError("existing name must not be updated")):
            self.assertTrue(home_state.initialize_display_name(self.db, "user", "Player"))
            self.assertEqual(home_state.menu(self.db, "user", economy)["name"], "Configured name")

    def test_home_name_validation_and_persistence_failures_leave_null_name_unchanged(self):
        self.create("user", 0)
        economy = numeric_rules.load_economy_rewards()
        with database.commander_transaction(self.db) as transaction:
            old = transaction.home_settings("user")
        for invalid_settings in ("{}", "not-json"):
            with self.subTest(settings=invalid_settings):
                with database.commander_transaction(self.db) as transaction:
                    transaction.update_home_settings("user", None, invalid_settings, *old[2:])
                for operation in (lambda: home_state.menu(self.db, "user", economy),
                                  lambda: home_state.initialize_display_name(self.db, "user", "Player")):
                    with self.assertRaises(ValueError):
                        operation()
                    with database.commander_transaction(self.db) as transaction:
                        self.assertEqual(transaction.home_settings("user"),
                                         (None, invalid_settings, *old[2:]))
        with database.commander_transaction(self.db) as transaction:
            transaction.update_home_settings("user", None, *old[1:])
        invalid_rules = {**numeric_rules.load_home_menu(), "initial_display_name": ""}
        with mock.patch.object(numeric_rules, "load_home_menu", return_value=invalid_rules):
            with self.assertRaises(ValueError):
                home_state.menu(self.db, "user", economy)
        with database.commander_transaction(self.db) as transaction:
            self.assertEqual(transaction.home_settings("user"), (None, *old[1:]))
        with mock.patch.object(character_inventory, "home_party",
                               side_effect=LookupError("formation unavailable")):
            with self.assertRaisesRegex(LookupError, "formation unavailable"):
                home_state.menu(self.db, "user", economy)
        with database.commander_transaction(self.db) as transaction:
            self.assertEqual(transaction.home_settings("user"), (None, *old[1:]))
        original_read = database.CommanderTransaction.home_settings

        def fail_readback(transaction, user_id):
            row = original_read(transaction, user_id)
            if row[0] is not None:
                raise RuntimeError("readback interrupted")
            return row

        with mock.patch.object(database.CommanderTransaction, "home_settings", fail_readback):
            with self.assertRaisesRegex(RuntimeError, "readback interrupted"):
                home_state.menu(self.db, "user", economy)
        with database.commander_transaction(self.db) as transaction:
            self.assertEqual(transaction.home_settings("user"), (None, *old[1:]))

    def test_concurrent_home_and_custom_name_write_preserve_custom_name(self):
        self.create("user", 0)
        settings = numeric_rules.load_home_menu()["initial_settings"]
        economy = numeric_rules.load_economy_rewards()
        with database.commander_transaction(self.db) as transaction:
            old = transaction.home_settings("user")
            transaction.update_home_settings("user", None, *old[1:])
        with ThreadPoolExecutor(max_workers=2) as executor:
            home = executor.submit(home_state.menu, self.db, "user", economy)
            custom = executor.submit(home_state.save_settings, self.db, "user", "Custom name", settings)
            self.assertIn(home.result()["name"], ("Player", "Custom name"))
            custom.result()
        self.assertTrue(home_state.initialize_display_name(self.db, "user", "Player"))
        self.assertEqual(home_state.menu(self.db, "user", economy)["name"], "Custom name")
        with database.commander_transaction(self.db) as transaction:
            self.assertEqual(transaction.home_settings("user")[0], "Custom name")

    def test_missing_mapping_never_becomes_a_default_or_inventory_grant(self):
        with self.assertRaises(LookupError):
            service.save_request(self.db, service.SAVE_CREATE_PATH, {
                "user_id": "user", "character_id": 0, "inviteCode": ""}, self.characters)
        self.assertFalse(database.save_exists(self.db, "user"))
        database.create_save(self.db, "legacy", 41)
        with database.inventory_transaction(self.db) as transaction:
            self.assertIsNone(transaction.commander_experience("legacy"))
        self.assertFalse(service.prepare_starter_inventory(
            self.db, "legacy", 41, self.characters, True))
        self.assertEqual(character_inventory.count(self.db, "legacy"), {"num": 0})
        with self.assertRaises(LookupError):
            service.character_list({"chara_id_list": "[1]"}, self.characters, True)
        self.assertIsNone(service.character_list({"chara_id_list": "[1]"}, None, True))
        self.create("user", 0)
        payload = self.payload("user")
        payload["adv_part_id"] = 9
        with self.assertRaises(LookupError):
            service.tutorial_story(self.db, payload, self.tutorials)

    def test_commander_experience_is_unbounded_transactional_and_isolated(self):
        self.create("user", 0)
        self.create("other", 1)
        value = 2 ** 100
        with database.inventory_transaction(self.db, write=True) as transaction:
            transaction.save_commander_experience("user", value)
            transaction.commit()
        with database.inventory_transaction(self.db) as transaction:
            self.assertEqual(transaction.commander_experience("user"), value)
            self.assertEqual(transaction.commander_experience("other"), 0)
        with self.assertRaises(RuntimeError):
            with database.inventory_transaction(self.db, write=True) as transaction:
                transaction.save_commander_experience("user", value + 1)
                raise RuntimeError("cancel")
        with database.inventory_transaction(self.db) as transaction:
            self.assertEqual(transaction.commander_experience("user"), value)
        with database.inventory_transaction(self.db, write=True) as transaction:
            with self.assertRaises(LookupError):
                transaction.save_commander_experience("missing", 1)
        self.assertTrue(database.delete_save(self.db, "user"))
        with database.inventory_transaction(self.db) as transaction:
            self.assertIsNone(transaction.commander_experience("user"))
            self.assertEqual(transaction.commander_experience("other"), 0)

    def test_commander_award_and_recovery_cap_share_one_transaction(self):
        recovery.initialize(self.db)
        self.create("user", 0)
        database.mark_tutorial_complete(self.db, "user")
        commander_rules = numeric_rules.load_commander_progression()
        resource_rules = numeric_rules.load_recovery_rules()
        old = commander_state.recovery_rules(1, resource_rules)
        recovery.update(self.db, "user", old, resource="stamina", amount=10, now=100)
        with self.assertRaises(RuntimeError):
            with database.commander_transaction(self.db) as transaction:
                updated = commander_state.award_in_transaction(
                    transaction, "user", 100, commander_rules, resource_rules, now=250)
                self.assertEqual(updated.level, 2)
                raise RuntimeError("reward failed")
        with database.inventory_transaction(self.db) as transaction:
            self.assertEqual(transaction.commander_experience("user"), 0)
        self.assertEqual(recovery.update(self.db, "user", old, now=250)["stamina"], 90)
        with database.commander_transaction(self.db) as transaction:
            updated = commander_state.award_in_transaction(
                transaction, "user", 100, commander_rules, resource_rules, now=250)
            self.assertEqual((updated.level, updated.experience), (2, 100))
        new = commander_state.recovery_rules(2, resource_rules)
        state = recovery.update(self.db, "user", new, now=250)
        self.assertEqual((state["stamina"], state["stamina_max"], state["stamina_next"], state["bp_max"]),
                         (90, 101, 150, 3))

    def test_replay_returns_actual_character_without_mutating_any_inventory(self):
        self.create("user", 0)
        payload = {**self.payload("user"), "select_chara_no": 2}
        replay = service.tutorial_replay(payload, self.characters, self.tutorials)
        self.assertEqual(replay["firstTeamList"], [89])
        self.assertEqual(replay["stockCharaList"][0]["char_id"], 89)
        self.assertEqual(character_inventory.stock(self.db, "user")["stock_array"][0]["char_id"], 41)
        self.assertEqual(database.starter_selection(self.db, "user"), 0)
        payload["select_chara_no"] = True
        with self.assertRaises(ValueError):
            service.tutorial_replay(payload, self.characters, self.tutorials)

    def test_signed_routes_and_missing_mapping(self):
        config = (b"example-cipher", b"example-signature", 63000)

        def request(path, payload, tutorials):
            plaintext = json.dumps(payload, separators=(",", ":"))
            encrypted = base64.b64encode(wire_protocol.transform(plaintext.encode(), config[0])).decode()
            body = urlencode({"data": encrypted, "signature": wire_protocol.sign(plaintext, config[1])}).encode()
            handler = object.__new__(app.AccountHandler)
            handler.path = path
            handler.headers = Message()
            handler.headers["Content-Length"] = str(len(body))
            handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
            handler.rfile, handler.wfile = io.BytesIO(body), io.BytesIO()
            handler.server = SimpleNamespace(db=self.db, original_config=config,
                                             character_inventory_enabled=True,
                                             character_catalog=self.characters,
                                             character_placeholder_defaults=False,
                                             recovery_rules=None,
                                             tutorial_definitions=tutorials)
            handler.signed_protocol_available = mock.Mock(return_value=True)
            handler.send_response, handler.send_header = mock.Mock(), mock.Mock()
            handler.end_headers, handler.respond = mock.Mock(), mock.Mock()
            app.AccountHandler.do_POST(handler)
            return handler

        payload = self.payload("user")
        missing = request(service.SAVE_CREATE_PATH,
                          {**payload, "character_id": 2, "inviteCode": ""}, None)
        missing.respond.assert_called_once_with(503, {"error": "character or tutorial definition unavailable"})
        self.assertFalse(database.save_exists(self.db, "user"))
        created = request(service.SAVE_CREATE_PATH,
                          {**payload, "character_id": 2, "inviteCode": ""}, self.tutorials)
        created.send_response.assert_called_once_with(200)
        for path, expected in ((service.TUTORIAL_BATTLE_PATH, ("chara_id", 89)),
                               (service.ADV_PART_PATH, ("start_event_id", 23)),
                               (service.TUTORIAL_CHARACTER_PATH, ("firstTeamList", [73]))):
            handler = request(path, {**payload, "select_chara_no": 1}, self.tutorials)
            handler.send_response.assert_called_once_with(200)
            plaintext = wire_protocol.transform(base64.b64decode(handler.wfile.getvalue()), config[0]).decode()
            body = json.loads(plaintext.split("\n", 2)[2])
            self.assertEqual(body[expected[0]], expected[1])
        handler = request(service.EQUIP_DATA_PATH, payload, self.tutorials)
        handler.send_response.assert_called_once_with(200)
        plaintext = wire_protocol.transform(base64.b64decode(handler.wfile.getvalue()), config[0]).decode()
        equipment = json.loads(plaintext.split("\n", 2)[2])["equipData"]
        slots = equipment["tbl_list"][0]["charaList"]
        self.assertEqual([slot["char_id"] for slot in slots], [89, -1, -1, -1, -1])
        self.assertIsInstance(slots[1]["param"]["em_cnat"], dict)
        self.assertEqual(slots[1]["param"]["em_name"], "")
        self.assertIsInstance(slots[1]["awake_param"], dict)
        self.assertEqual(set(slots[1]), set(slots[0]))
        self.assertEqual(set(slots[1]["param"]), set(slots[0]["param"]))
        self.assertEqual(set(slots[1]["awake_param"]), set(slots[0]["awake_param"]))
        database.initialize_mail_rewards(self.db)
        recovery.initialize(self.db)
        with database.commander_transaction(self.db) as transaction:
            commander_state.award_in_transaction(
                transaction, "user", 100, numeric_rules.load_commander_progression(),
                numeric_rules.load_recovery_rules())
        handler = request(service.MY_PAGE_PATH, payload, self.tutorials)
        handler.send_response.assert_called_once_with(200)
        plaintext = wire_protocol.transform(base64.b64decode(handler.wfile.getvalue()), config[0]).decode()
        home = json.loads(plaintext.split("\n", 2)[2])
        self.assertEqual((home["user_status"]["lv"], home["user_status"]["exp"],
                          home["user_status"]["ryo"], home["user_status"]["bp_max"]), (2, 100, 1000, 3))
        self.assertEqual((home["lv_status"]["pl_maxconsumption"], home["numEquipTable"],
                          home["numStockChara"]), (101, 1, 1))
        initial_home = request(service.HOME_PARAM_PATH, {**payload, "vc": "63000"}, self.tutorials)
        initial_home.send_response.assert_called_once_with(200)
        plaintext = wire_protocol.transform(base64.b64decode(initial_home.wfile.getvalue()), config[0]).decode()
        self.assertEqual(json.loads(plaintext.split("\n", 2)[2])["name"], "Player")
        settings = numeric_rules.load_home_menu()["initial_settings"]
        home_state.save_settings(self.db, "user", "Stored player", settings)
        with (mock.patch.object(app.tutorial_fixture, "build_home_menu",
                                side_effect=AssertionError("home fixture must not run"), create=True),
              mock.patch.object(app.tutorial_fixture, "build_tutorial_home",
                                side_effect=AssertionError("mypage fixture must not run"), create=True)):
            handler = request(service.HOME_PARAM_PATH, {**payload, "vc": "63000"}, self.tutorials)
            handler.send_response.assert_called_once_with(200)
            plaintext = wire_protocol.transform(base64.b64decode(handler.wfile.getvalue()), config[0]).decode()
            menu = json.loads(plaintext.split("\n", 2)[2])
            self.assertEqual((menu["name"], len(menu["pp"]), menu["btn"]), ("Stored player", 5, []))
            spent = request(service.USE_BP_PATH, payload, self.tutorials)
            spent.send_response.assert_called_once_with(200)
            handler = request(service.MY_PAGE_PATH, payload, self.tutorials)
            handler.send_response.assert_called_once_with(200)
            plaintext = wire_protocol.transform(base64.b64decode(handler.wfile.getvalue()), config[0]).decode()
            self.assertEqual(json.loads(plaintext.split("\n", 2)[2])["user_status"]["bp"], 2)
        update_name = request(service.UPDATE_DISPLAY_NAME_PATH, payload, self.tutorials)
        update_name.send_response.assert_called_once_with(200)
        boss = {**payload, "damage": 10, "medal_boost_rate": 1.0}
        self.assertEqual(service.boss_result(self.db, boss)["now_bp"], 2)
        self.assertTrue(database.record_tutorial_mission_battle(self.db, "user", "recorded"))
        play = request(service.ADV_PLAY_FLAG_PATH, {**payload, "event_type": 0}, self.tutorials)
        play.send_response.assert_called_once_with(200)
        self.assertEqual(database.played_story_events(self.db, "user"), [(6, 0)])
        bad_play = request(service.ADV_PLAY_FLAG_PATH,
                           {**payload, "adv_part_id": 1, "event_type": 0}, self.tutorials)
        bad_play.respond.assert_called_once_with(404, {"error": "not found"})
        handler = request(service.CHARACTER_COLLECTION_PATH, payload, self.tutorials)
        handler.send_response.assert_called_once_with(200)
        plaintext = wire_protocol.transform(base64.b64decode(handler.wfile.getvalue()), config[0]).decode()
        entries = json.loads(plaintext.split("\n", 2)[2])["chara_array"]
        self.assertEqual([entry["got_flag"] for entry in entries], [False, True, False])
        self.assertEqual(character_inventory.count(self.db, "user"), {"num": 1})


if __name__ == "__main__":
    unittest.main()
