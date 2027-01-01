from game import training
from game import tutorial
import copy
import base64
import io
import json
import tempfile
import unittest

from tests import definition_fixtures, home_fixtures, inventory_fixtures, player_fixtures
from tests.fixtures import replace_catalog
from database import core
from database.commander import CommanderTransaction
from database.inventory import InventoryTransaction
from database.character import CharacterInventoryTransaction
from tests.mysql_instance import seed_db, test_db
from .isolated_server import run as run_isolated
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import urlencode

from web import account_handler
from game import character_definitions as definitions
from game import character_detail
from game import character_inventory
from game import commander_state
from game import home_state
import database
import game.player
from database import definitions as definition_database
from game import gacha
from host import launcher as server_main
from game import numeric_rules
from game import recovery
from client import service
from game import skill_definitions
from . import fixtures
from game import tutorial_catalog
from client import wire_protocol


def definition(character_id=41, model_id=17, collection_no=3):
    """Deliberate test identities, never shipped character data."""
    param = {key: 0 for key in definitions.PARAM_IDENTIFIERS}
    param.update({"em_id": character_id, "model_id": model_id, "rarity_id": 2, "em_maxlv": 50,
                  "em_name": "Test character", "em_race_name": "", "has_description": False})
    for key in definitions.PARAM_INTS | definitions.PARAM_LONGS:
        param[key] = 100
    param["em_grace_max"] = 0
    for key in definitions.PARAM_DOUBLES:
        param[key] = 100.0
    param["em_spat"] = {key: 0 for key in skill_definitions.SPECIAL_INTS}
    param["em_spat"].update({key: "" for key in skill_definitions.SPECIAL_STRINGS})
    for key in definitions.SKILLS:
        param[key] = {field: 0 for field in definition_fixtures.SKILL_IDENTIFIERS}
        param[key].update({field: "" for field in skill_definitions.SKILL_STRINGS})
        param[key].update({field: 100 for field in skill_definitions.SKILL_INTS
                           - definition_fixtures.SKILL_IDENTIFIERS})
        param[key].update({field: 100.0 for field in skill_definitions.SKILL_NUMBERS})
    return {"id": character_id, "name": "Test character", "model_id": model_id,
            "star_id": 2, "collection_no": collection_no, "param": param, "awake_model_id": 0,
            "costume_model_id": None}


def records(rows):
    identities, parameters, skills, effects, stars, collections = [], [], [], [], [], []
    for index, row in enumerate(rows):
        row = copy.deepcopy(row)
        param = row.pop("param")
        collection_no = row.pop("collection_no")
        for field in ("awake_skill_1", "awake_skill_2", "awake_skill_3"):
            param.pop(field, None)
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
        if not any(star["star_id"] == row["star_id"] for star in stars):
            stars.append({"star_id": row["star_id"], "star_level": 3})
    return identities, parameters, skills, effects, stars, collections, {}


def parse_rows(rows):
    return definitions.parse(*records(rows), indexes=definition_fixtures.read_indexes(seed_db()))


def catalog():
    return parse_rows([definition(), definition(73, 28, 1), definition(89, 52, 2)])


def add_tutorial_soldiers(characters):
    soldiers = []
    for color, key in enumerate((21, 25, 29, 33, 37)):
        row = definition(key, key, key)
        row["param"]["em_attribute"] = color
        soldiers.append(row)
    characters.update(parse_rows(soldiers))


def tutorial_rows():
    return [{"selection": selection, "character_id": character_id, "stories": [{
        "adv_part_id": 6, "area_id": -1,
        "response": {"top_event_id": 11 + selection, "start_event_id": 21 + selection,
                     "end_event_id": 31 + selection, "home_event_id": 41 + selection,
                     "area_id": -1, "advPartId": 6},
    }]} for selection, character_id in enumerate((41, 73, 89))]


class CharacterProjectionTests(unittest.TestCase):
    def setUp(self):
        row = definition(1, 1, 1)
        row["param"]["em_spat"]["em_spatname"] = "Special one"
        row["param"]["em_cnat"]["em_cnatname"] = "Skill one"
        row["param"]["em_cnat2"]["em_cnatname"] = "Skill two"
        self.catalog = parse_rows([row, definition(2, 2, 2)])
        self.character = definitions.stock_character(self.catalog, 1, db=seed_db())
        self.character.update(lv=7, exp=13, favorites=1)
        self.transaction = mock.Mock()
        self.transaction.save_exists.return_value = True
        self.transaction.selected_formation.return_value = (0,)
        self.transaction.grace_capabilities.return_value = {}

    def read(self, character=None, catalog=None, row_id=1, serial_no=0):
        stored = self.character if character is None else character
        data = copy.deepcopy(stored)
        self.transaction.formation_data.return_value = [(0, 0, row_id, serial_no, data)]
        self.transaction.character_stock.return_value = [(data, row_id, serial_no)]
        with mock.patch.object(core, "transaction") as context:
            context.return_value.__enter__.return_value = self.transaction
            equipment = character_inventory.equip_data(mock.sentinel.db, "user", catalog)
            stock = character_inventory.stock(mock.sentinel.db, "user", catalog)
        return equipment["equipData"]["tbl_list"][0]["charaList"][0], stock[0]

    def test_grace_capabilities_loaded_once_per_projection(self):
        self.transaction.grace_capabilities.return_value = {1: 2}
        self.transaction.formation_data.return_value = [
            (table, 0, 1, 0, copy.deepcopy(self.character)) for table in range(3)]
        data = character_inventory.equip_data_in_transaction(self.transaction, "user", self.catalog)
        self.transaction.grace_capabilities.assert_called_once_with("user")
        for table in data["equipData"]["tbl_list"]:
            self.assertEqual(table["charaList"][0]["param"]["em_grace_max"], 2)
        self.transaction.grace_capabilities.reset_mock()
        self.transaction.character_stock.return_value = [
            (dict(self.character, serial_no=serial), 1, serial) for serial in range(3)]
        with mock.patch.object(core, "transaction") as context:
            context.return_value.__enter__.return_value = self.transaction
            stock = character_inventory.stock(mock.sentinel.db, "user", self.catalog)
        self.transaction.grace_capabilities.assert_called_once_with("user")
        self.assertEqual([unit["param"]["em_grace_max"] for unit in stock], [2, 2, 2])

    def test_team_cost_is_independent_of_star_level_and_awakening(self):
        docs = records([definition(), definition(73, 18, 4)])
        docs[1][1]["param"]["cost"] = 17
        for level in range(1, 8):
            docs[4][0]["star_level"] = level
            catalog = definitions.parse(*docs, indexes=definition_fixtures.read_indexes(seed_db()))
            unit = definitions.stock_character(catalog, 41, db=seed_db())
            self.assertEqual(unit["param"]["cost"], 100)
            self.assertEqual(unit["param"]["rarity_id"], 2)
            self.assertEqual(unit["awake_param"]["cost"], 100)
            self.assertEqual(catalog[73]["param"]["cost"], 17)
        self.assertEqual(docs[1][0]["param"]["cost"], 100)
        docs[1][0]["param"]["cost"] = -1
        with self.assertRaisesRegex(ValueError, "team cost"):
            definitions.parse(*docs, indexes=definition_fixtures.read_indexes(seed_db()))

    def test_player_growth_reaches_bounds_without_changing_enemy_source(self):
        from ctypes import c_float
        source = self.catalog[1]["param"]
        source.update(em_maxlv=100, em_hpmini=100, em_hpmax=3912, em_atmini=100,
                      em_atmax=4303, em_remini=100, em_remax=107,
                      em_hprate=1., em_atrate=1., em_rerate=1.)
        saved = definitions.stock_character(self.catalog, 1, db=seed_db())
        original = copy.deepcopy(saved)
        saved["param"].update(em_hprate=1., em_atrate=1., em_rerate=1.)
        for unit in (original, *self.read(saved, self.catalog)):
            for prefix in ("em_hp", "em_at", "em_re"):
                rate = c_float(unit["param"][prefix + "rate"]).value
                self.assertEqual(100 + int(c_float(rate * 99).value), source[prefix + "max"])
        self.assertEqual(source["em_hprate"], 1.)
        self.assertEqual(saved["param"]["em_hprate"], 1.)

    def test_player_growth_preserves_unconfigured_cards_and_explicit_rates(self):
        source = self.catalog[1]["param"]
        source.update(em_maxlv=20, em_hpmini=100, em_hpmax=100, em_atmini=100,
                      em_atmax=100, em_remini=100, em_remax=100,
                      em_hprate=1., em_atrate=1., em_rerate=1.)
        self.assertEqual(definitions.stock_character(self.catalog, 1, db=seed_db())["param"]["em_hprate"], 1.)
        source.update(em_atmax=300, em_atrate=2.5)
        param = definitions.stock_character(self.catalog, 1, db=seed_db())["param"]
        self.assertEqual((param["em_atrate"], param["em_hprate"]), (2.5, 0.))

    def test_saved_stats_refresh_together_without_changing_owned_progress(self):
        saved = copy.deepcopy(self.character)
        values = dict(em_hpmini=3410, em_hpnow=3410, em_hpmax=5390, em_atmini=2000,
                      em_atmax=2990, em_remini=1945, em_remax=2440)
        self.catalog[1]["param"].update(**values, em_maxlv=100, em_hprate=1., em_atrate=1., em_rerate=1.)
        for unit in self.read(saved, self.catalog):
            self.assertEqual(unit["param"]["em_maxlv"], 100)
            self.assertEqual({k: unit["param"][k] for k in values}, values)
            self.assertEqual([unit["param"][f"em_{k}rate"] for k in ("hp", "at", "re")], [20., 10., 5.])
            self.assertEqual((unit["lv"], unit["exp"], unit["favorites"]), (7, 13, 1))
            self.assertEqual(unit["awake_param"], self.character["awake_param"])
        self.assertEqual(saved["param"]["em_hpmini"], 100)

    def test_saved_cost_is_refreshed_for_stock_and_formation(self):
        saved = definitions.stock_character(self.catalog, 1, db=seed_db())
        saved["param"]["cost"] = 27
        formation, stock = self.read(saved, self.catalog)
        self.assertEqual(formation, stock)
        self.assertEqual(stock["param"]["cost"], self.catalog[1]["param"]["cost"])
        self.assertEqual(saved["param"]["cost"], 27)

    def test_incomplete_skill_objects_are_rejected_even_with_a_catalog(self):
        for field in ("em_spat", "em_cnat", "em_cnat2"):
            saved = copy.deepcopy(self.character)
            del saved["param"][field]
            with self.subTest(field=field), self.assertRaises(character_inventory.FormationUnavailable) as caught:
                self.read(saved, self.catalog)
            self.assertEqual(caught.exception.diagnostics["projection_failure"], "invalid_character_instance")
            self.assertEqual(caught.exception.diagnostics["issues"][0]["field"], "param." + field)
        self.transaction.add_character.assert_not_called()

    def test_missing_or_conflicting_definition_and_identity_remain_explicit_failures(self):
        for case in ("wrong_id", "row_id", "serial", "model", "star_id", "book_no", "wrong_type"):
            character = copy.deepcopy(self.character)
            catalog = self.catalog
            row_id, serial_no = 1, 0
            if case == "book_no":
                character["param"]["book_no"] = "invalid"
            elif case == "wrong_id":
                catalog = {2: self.catalog[2]}
            elif case == "row_id":
                row_id = 2
            elif case == "serial":
                serial_no = 9
            elif case == "model":
                character["param"]["model_id"] = 2
            elif case == "star_id":
                character["param"]["rarity_id"] = 999
            else:
                character["param"]["em_spat"] = None
            with self.subTest(case=case), self.assertRaises(character_inventory.FormationUnavailable) as caught:
                self.read(character, catalog, row_id, serial_no)
            self.assertEqual(caught.exception.reason, "formation_character_not_cloneable")
            self.assertIn(caught.exception.diagnostics["projection_failure"],
                          ("invalid_character_instance", "character_identity_or_definition_mismatch",
                           "complete_character_definition_unavailable"))

    def test_existing_skill_snapshot_is_resolved_against_current_character_definition(self):
        complete = definitions.stock_character(self.catalog, 1, db=seed_db())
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
            definitions.parse(*documents, indexes=definition_fixtures.read_indexes(seed_db()))
        documents = records([definition(1, 1, 1)])
        documents[2][1]["effect_id"] = 998
        with self.assertRaisesRegex(ValueError, "skill_id=1 effect_id=998"):
            definitions.parse(*documents, indexes=definition_fixtures.read_indexes(seed_db()))
        documents = records([definition(1, 1, 1)])
        documents[1][0]["skill_ids"]["em_spat"] = 1
        with self.assertRaisesRegex(ValueError, "kind mismatch: character_id=1 field=em_spat skill_id=1"):
            definitions.parse(*documents, indexes=definition_fixtures.read_indexes(seed_db()))

    def test_catalog_cannot_replace_an_invalid_inventory_instance(self):
        bad = copy.deepcopy(self.character)
        del bad["param"]["em_spat"]
        for catalog in (None, self.catalog, definitions.load(seed_db())):
            with self.assertRaises(character_inventory.FormationUnavailable) as caught:
                self.read(bad, catalog)
            details = caught.exception.diagnostics
            self.assertEqual((details["selected_table_id"], details["table_id"], details["slot_position"],
                              details["char_id"], details["serial_no"]), (0, 0, 0, 1, 0))
            self.assertEqual(details["projection_failure"], "invalid_character_instance")


class ProvisionalCharacterCatalogTests(unittest.TestCase):
    def test_seed_uses_reported_stats_and_does_not_assign_skills_by_id(self):
        catalog = definitions.load(seed_db())
        # [FC2 武将 No.228](../tools/character_data/character_sources.json) 关联模型 261。
        unit = catalog[261]["param"]
        self.assertEqual((unit["model_id"], unit["cost"], unit["em_maxlv"]), (261, 11, 45))
        self.assertEqual((unit["em_hpmini"], unit["em_hpnow"], unit["em_hpmax"]), (430, 430, 651))
        self.assertEqual((unit["em_atmini"], unit["em_atmax"], unit["em_remini"], unit["em_remax"]),
                         (459, 761, 55, 80))
        self.assertEqual((unit["em_spat"]["em_spatname"], unit["em_cnat"]["em_cnatname"]),
                         ("桜華", "斥候の達人LV2"))
        # 同形态的属性有独立记录，不依赖三围是否齐全。
        self.assertEqual(catalog[445]["param"]["em_attribute"], 4)
        self.assertEqual(catalog[5046]["param"]["em_attribute"], 1)
        self.assertTrue(definitions.stock_character(catalog, 2005, db=seed_db())["skill"])
        for key in (5181, 10080):
            card = definitions.stock_character(catalog, key, db=seed_db())
            self.assertEqual(card["param"]["em_spat"]["em_geo"], 0)
            self.assertEqual(card["skill"], [])

    def test_direct_index_references_expand_complete_parameters(self):
        documents = list(records([definition(), definition(73, 28, 1)]))
        library = skill_definitions.parse(documents[2], documents[3], definition_fixtures.read_indexes(seed_db()))
        selected = (("em_spat", 0), ("em_cnat", 126), ("em_cnat2", 0),
                    ("em_cnat3", None), ("em_cnat4", 40))
        for field, index in selected:
            skill_id = documents[1][0]["skill_ids"][field]
            param = dict(library[skill_id]["param"])
            type_field = "em_geo" if field == "em_spat" else "em_cnattypeid"
            del param[type_field]
            prefix = "em_spat" if field == "em_spat" else "em_cnat"
            param[prefix + "name"] = "Example"
            param[prefix + "inst"] = "Example description"
            documents[1][0]["skill_ids"][field] = {"type_index": index, "param": param}

        catalog = definitions.parse(*documents, indexes=definition_fixtures.read_indexes(seed_db()))
        self.assertEqual(len(documents[2]), 10)
        for field, index in selected:
            type_field = "em_geo" if field == "em_spat" else "em_cnattypeid"
            self.assertEqual(catalog[41]["param"][field][type_field],
                             0 if index is None else index + 1)
        stock = definitions.stock_character(catalog, 41, db=seed_db())
        character_inventory.encode_character(stock)
        status = {field: catalog[41]["param"][field] for field in character_detail.STATUS_FIELDS}
        self.assertEqual(character_detail.status(status), status)
        stock["param"]["em_cnat"]["em_cnat_red"] = 999
        self.assertNotEqual(catalog[41]["param"]["em_cnat"]["em_cnat_red"], 999)
        self.assertEqual(catalog[73]["param"]["em_cnat"]["em_cnattypeid"], 0)

    def test_load_reports_referenced_known_placeholders_without_claiming_other_entries(self):
        documents = list(records([definition(), definition(73, 28, 1)]))
        documents[2][0].update(name="Default special", description="Default special attack.")
        indexes = definition_fixtures.read_indexes(seed_db())
        with (mock.patch.object(definition_database, "read_catalog", return_value=(documents, indexes, ({}, {}))),
              self.assertLogs(level="WARNING") as logs):
            catalog = definitions.load("catalog")
        self.assertEqual(len(catalog), 2)
        self.assertIn("characters=1", logs.output[0])
        self.assertIn("not original skills or mappings", logs.output[0])
        self.assertIn("Other entries are not verified", logs.output[0])

        documents[1][0]["skill_ids"]["em_spat"] = documents[1][1]["skill_ids"]["em_spat"]
        with (mock.patch.object(definition_database, "read_catalog", return_value=(documents, indexes, ({}, {}))),
              self.assertNoLogs(level="WARNING")):
            definitions.load("catalog")

    def test_launcher_loads_configured_mysql_catalog(self):
        with tempfile.TemporaryDirectory() as directory:
            with (mock.patch.object(server_main.account_server, "AccountServer") as create,
                  mock.patch.object(server_main.logging, "basicConfig"),
                  mock.patch.object(server_main.logging, "getLogger"),
                  mock.patch.object(definitions, "load", wraps=definitions.load) as load):
                run_isolated(directory)
            db = create.call_args.args[1]
            load.assert_called_once_with(db)
            loaded = create.call_args.kwargs["character_catalog"]
            self.assertEqual(len(loaded), 7547)
            character_inventory.encode_character(definitions.stock_character(loaded, next(iter(loaded)), db=db))

    def test_bundled_catalog_exactly_covers_models_with_fox_protocol_ids(self):
        with self.assertNoLogs(level="INFO"):
            catalog = definitions.load(seed_db())
        self.assertEqual(len(catalog), 7547)
        self.assertCountEqual(catalog, [row["model_id"] for row in catalog.values()])
        self.assertEqual({i: r["model_id"] for i, r in catalog.items() if i != r["model_id"]},
                         {4039: 8529, 4040: 8530, 4041: 8531,
                          8529: 4039, 8530: 4040, 8531: 4041})
        for character_id, row in catalog.items():
            with self.subTest(character_id=character_id):
                character = definitions.stock_character(catalog, character_id, db=seed_db())
                character_inventory.encode_character(character)
                awake = character["awake_param"]
                if awake["lv"] == 0:
                    self.assertEqual((awake["hp_up"], awake["atk_up"], awake["rec_up"], awake["sp_up"]),
                                     (0, 0, 0, 0))
                param = character["param"]
                self.assertEqual((param["em_cnt"], param["em_money"], param["em_exp"],
                                  param["em_def"], param["em_defrate"]), (0, 0, 0, 0, 0.0))
                status = {field: row["param"][field] for field in character_detail.STATUS_FIELDS}
                character_detail.status(status)
                for field in ("em_spat", *definitions.SKILLS):
                    self.assertTrue(character["param"][field])
        for unknown in (0, 2 ** 31 - 1):
            with self.subTest(unknown=unknown), self.assertRaises(LookupError):
                definitions.stock_character(catalog, unknown, db=seed_db())

class CharacterDefinitionTests(unittest.TestCase):
    def test_guide_cards_project_cost_and_awakening_fee(self):
        db = seed_db()
        catalog = definitions.load(db)
        for model in (2943, 7558):
            unit = definitions.stock_character(catalog, model, db=db)
            self.assertEqual((unit["param"]["model_id"], unit["param"]["cost"]), (model, 20))
        self.assertEqual(unit["awake_param"]["cost"] * 2, 1000)

    def test_video_card_and_level_99_are_projected_to_inventory(self):
        db = seed_db()
        catalog = definitions.load(db)
        unit = definitions.stock_character(catalog, 9140, db=db)
        p = unit["param"]
        self.assertEqual((p["cost"], p["em_maxlv"], p["em_hpmax"], p["em_atmax"], p["em_remax"]),
                         (34, 90, 3346, 3723, 1442))
        self.assertEqual((p["em_spat"]["em_spatname"], p["em_spat"]["em_geo"]), ("神送り", 13))
        self.assertEqual(p["em_cnat"]["em_cnatname"], "反撃の名人LV5")
        self.assertEqual([p[f"awake_skill_{i}"] for i in (1, 2, 3)], [5, 15, 35])
        self.assertEqual(p["em_cnat4"]["em_cnatname"], "黒たぬき寄せ盃LV3")
        by_model = {u["param"]["model_id"]: u["param"] for u in catalog.values()}
        for model in (8527, 7633, 7635, 7629, 200020, 200021):
            self.assertEqual(by_model[model]["em_maxlv"], 99)
        self.assertEqual(by_model[8527]["cost"], 40)
        self.assertEqual(by_model[8527]["em_spat"]["em_spatname"], "極楽激")

    def test_catalog_roundtrips_optional_costume_without_equipping_it(self):
        hero = dict(definition(), awake_model_id=29, costume_model_id=57)
        with tempfile.TemporaryDirectory() as directory:
            output = test_db(directory)
            replace_catalog(output, records([hero, definition(73, 28, 1)]),
                            definition_fixtures.read_indexes(seed_db()))
            catalog = definitions.load(output)
            self.assertEqual(catalog[41]["costume_model_id"], 57)
            self.assertIsNone(catalog[73]["costume_model_id"])
            self.assertEqual(catalog[41]["collection_no"], 3)
            card = definitions.stock_character(catalog, 41, db=output)
            self.assertEqual(card["param"]["model_id"], 17)
            self.assertEqual(catalog[41]["awake_model_id"], 29)
            self.assertEqual(card["awake_param"]["awake_model_id"], 0)
            self.assertEqual(card["costume_change_id"], 0)
            self.assertEqual(card["param"]["costume_change_id"], 0)
            self.assertNotIn("costume_model_id", card["param"])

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
        characters = {32000: {"name": "Explicit", "model_id": 28, "star_id": 2}}
        self.assertEqual(service.character_list(
            {"chara_id_list": "[32000]"}, characters, story_characters=definitions.load_story_character(seed_db())),
            {"nameList": ["Explicit"], "modelIdList": [28], "rarityList": [2]})

    def test_story_character_rejects_model_not_in_resource_manifest(self):
        invalid = {"id": 32000, "name": "NPC", "model_id": 2147483647, "star_id": 0}
        with mock.patch.object(definition_database, "read_story_characters", return_value=[invalid]):
            with self.assertRaisesRegex(ValueError, "invalid story character definition"):
                definitions.load_story_character(seed_db())

    def test_shared_skill_validation_does_not_repeat_for_each_character(self):
        one = records([definition()])
        two = copy.deepcopy(one)
        extra = records([definition(73, 28, 1)])
        for index in (0, 1, 5):
            two[index].extend(extra[index])
        two[1][1]["skill_ids"] = copy.deepcopy(one[1][0]["skill_ids"])
        with mock.patch.object(skill_definitions, "validate_skill", wraps=skill_definitions.validate_skill) as validate:
            definitions.parse(*one, indexes=definition_fixtures.read_indexes(seed_db()))
            one_count = validate.call_count
            validate.reset_mock()
            catalog = definitions.parse(*two, indexes=definition_fixtures.read_indexes(seed_db()))
            self.assertEqual(validate.call_count, one_count)
        original = copy.deepcopy(catalog[73])
        catalog[41]["param"]["em_cnat"]["em_cnat_red"] = 999.0
        self.assertEqual(catalog[73], original)

    def test_catalog_load_is_silent_and_database_edits_remain_visible(self):
        documents = records([definition(), definition(73, 28, 1)])
        documents[2][5]["name"] = "Second special"
        with tempfile.TemporaryDirectory() as directory:
            output = test_db(directory)
            replace_catalog(output, documents, definition_fixtures.read_indexes(seed_db()))
            with self.assertNoLogs(level="INFO"):
                first = definitions.load(output)
            special = documents[1][1]["skill_ids"]["em_spat"]
            definition_fixtures.assign_specials(output, [(41, special)])
            second = definitions.load(output)
            self.assertEqual(second[41]["param"]["em_spat"], second[73]["param"]["em_spat"])
            self.assertNotEqual(first[41]["param"]["em_spat"], first[73]["param"]["em_spat"])

    def test_shared_skill_references_stay_independent_from_records_and_other_characters(self):
        documents = records([definition(), definition(73, 28, 1)])
        shared = documents[1][0]["skill_ids"]
        documents[1][1]["skill_ids"] = dict(shared)
        shared["em_cnat2"] = shared["em_cnat"]
        documents[1][1]["skill_ids"]["em_cnat2"] = shared["em_cnat"]
        before = copy.deepcopy(documents)
        first = definitions.parse(*documents, indexes=definition_fixtures.read_indexes(seed_db()))
        expected = copy.deepcopy(first)
        self.assertEqual(documents, before)
        first[41]["param"]["em_cnat"]["em_cnat_red"] = 999.0
        first[41]["param"]["em_spat"]["em_geo"] = 999
        first[41]["awake_param"]["hp_up"] = 999
        self.assertEqual(first[41]["param"]["em_cnat2"], expected[41]["param"]["em_cnat2"])
        self.assertEqual(first[73], expected[73])
        self.assertEqual(documents, before)
        self.assertEqual(definitions.parse(*documents, indexes=definition_fixtures.read_indexes(seed_db())), expected)

    def test_complete_parameters_preserve_types_and_editable_values(self):
        row = definition()
        row["param"]["em_hpmini"] = 2 ** 32
        row["param"]["em_hpmax"] = 2 ** 32 + 1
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
        character = definitions.stock_character({41: parsed}, 41, db=seed_db())
        self.assertEqual((character["lv"], character["exp"], character["grace"], character["skill"]),
                         (1, 0, [], []))
        character["param"]["em_cnat"]["em_cnat_pink"] = 1
        self.assertEqual(param["em_cnat"]["em_cnat_pink"], 100)
        changed = definition()
        changed["param"]["em_atmini"] = 120
        changed["param"]["em_atmax"] = 180
        changed["param"]["em_cnat"]["em_cnat_red"] = 130.0
        instance = definitions.stock_character(parse_rows([changed]), 41, db=seed_db())
        self.assertEqual((instance["param"]["em_atmini"], instance["param"]["em_cnat"]["em_cnat_red"]),
                         (120, 130.0))

    def test_growth_endpoints_must_be_nonnegative_and_ordered(self):
        for prefix in ("em_hp", "em_at", "em_re"):
            for low, high in ((-1, 1), (150, 149)):
                row = definition()
                row["param"][prefix + "mini"] = low
                row["param"][prefix + "max"] = high
                with self.subTest(prefix=prefix, low=low), self.assertRaisesRegex(ValueError, "初始值"):
                    parse_rows([row])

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
            definitions.stock_character(catalog(), 1, db=seed_db())
        with self.assertRaises(ValueError):
            definitions.parse([], [], [], [], [], [], {}, indexes=definition_fixtures.read_indexes(seed_db()))

    def test_database_requires_verified_associations(self):
        documents = records([definition(), definition(73, 28, 1)])
        documents[2][1]["name"] = "First skill"
        documents[3][1]["param"]["em_cnat_red"] = 130.0
        documents[2][6]["name"] = "Second skill"
        documents[3][6]["param"]["em_cnat_red"] = 170.0
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            indexes = definition_fixtures.read_indexes(seed_db())
            replace_catalog(path, documents, indexes)
            actual = definitions.load(path)
            self.assertEqual(actual[41]["param"]["em_cnat"]["em_cnatname"], "First skill")
            self.assertEqual(actual[41]["param"]["em_cnat"]["em_cnat_red"], 130.0)
            self.assertEqual(actual[73]["param"]["em_cnat"]["em_cnatname"], "Second skill")
            self.assertEqual(actual[73]["param"]["em_cnat"]["em_cnat_red"], 170.0)
            documents[2][1]["effect_id"] = 99999
            invalid = test_db(Path(directory) / "invalid")
            replace_catalog(invalid, documents, indexes)
            with self.assertRaises(ValueError):
                definitions.load(invalid)

    def test_collection_shows_unowned_without_granting_or_inventing_ids(self):
        characters = catalog()
        owned = definitions.stock_character(characters, 41, db=seed_db())
        stock = [owned]
        before = copy.deepcopy(stock)
        entries = inventory_fixtures.from_stock(stock, characters, acquired={73, 89})
        self.assertEqual([item["collection_no"] for item in entries], [1, 2, 3])
        self.assertEqual([item["param"]["em_id"] for item in entries], [73, 89, 41])
        self.assertEqual([item["param"]["model_id"] for item in entries], [28, 52, 17])
        self.assertEqual([item["got_flag"] for item in entries], [False, False, True])
        self.assertTrue(all(item["find_flag"] for item in entries))
        entries[-1]["param"]["model_id"] = 0
        self.assertEqual(characters[41]["param"]["model_id"], 17)
        self.assertEqual(stock, before)
        characters[73]["description"] = "紹介"
        characters[73]["param"]["has_description"] = True
        view = character_detail.public_detail(73, characters, want_status=False)
        self.assertEqual(view, {"name": characters[73]["param"]["em_name"], "description": "紹介"})
        self.assertEqual(stock, before)
        with self.assertRaises(LookupError):
            inventory_fixtures.from_stock(stock)
        with self.assertRaises(LookupError):
            inventory_fixtures.from_stock(stock, {73: characters[73]})


class TutorialAcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = test_db(self.temp.name)
        self.characters = catalog()
        fixtures.publish_rarities(self.db, self.characters)
        self.tutorials = tutorial_catalog.parse(tutorial_rows(), self.characters)

    def create(self, user_id, selection):
        with mock.patch.object(recovery.server_clock, "unix_seconds", return_value=100):
            return self.create_at_current_time(user_id, selection)

    def create_at_current_time(self, user_id, selection):
        return service.save_request(self.db, service.SAVE_CREATE_PATH, {
            "user_id": user_id, "character_id": selection, "inviteCode": "",
        }, self.characters, self.tutorials)

    @staticmethod
    def payload(user_id):
        return {"user_id": user_id, "session_id": "test", "device_id": "test",
                "cam_mode": False, "adv_part_id": 6, "area_id": -1}

    def test_mypage_reads_one_snapshot(self):
        self.create("user", 0)
        commander = numeric_rules.load_commander_progression(self.db)
        resources = numeric_rules.load_recovery_rules(self.db)
        with mock.patch.object(database.core, "connect", wraps=database.core.connect) as connect:
            page = home_state.mypage(self.db, "user", commander, resources, now=100, catalog=self.characters)
            self.assertEqual(connect.call_count, 1)
        self.assertEqual(page["numStockChara"], 1)
        self.assertEqual(page["user_status"]["tutorial_step"], player_fixtures.tutorial_progress(self.db, "user"))
        self.assertEqual(page["new_mail_num"], game.player.unopened_mail_count(self.db, "user"))

    def test_mypage_recovery_commit_point_and_retry(self):
        self.create("user", 0)
        commander = numeric_rules.load_commander_progression(self.db)
        resources = numeric_rules.load_recovery_rules(self.db)
        with core.transaction(self.db, CommanderTransaction) as tx:
            tx.save("user", 5, 100, 2, 100, tx.read("user")[4:])

        def state():
            with core.transaction(self.db, CommanderTransaction) as tx:
                return tx.read("user")[:4]

        def request():
            return home_state.mypage(self.db, "user", commander, resources, now=4000, catalog=self.characters)

        for owner, name in ((character_inventory, "equip_data_in_transaction"),
                            (tutorial, "mypage_summary"), (home_state.shop_limits, "saved_limits"),
                            (home_state.shop_catalog, "items")):
            with mock.patch.object(owner, name, side_effect=ValueError("snapshot")), self.assertRaisesRegex(
                    ValueError, "snapshot"):
                request()
            self.assertEqual(state(), (5, 100, 2, 100))
        # Shop definitions now belong to the read snapshot. Formatting the
        # response after it closes must still preserve committed recovery.
        with mock.patch.object(tutorial, "mypage_summary", return_value={"new_tutorial": False}), \
                self.assertRaisesRegex(KeyError, "tutorial_step"):
            request()
        committed = state()
        self.assertEqual(committed, (15, 4000, 3, 4000))
        user = request()["user_status"]
        self.assertEqual((user["stamina"], user["bp"]), (15, 3))
        self.assertEqual(state(), committed)

    def test_mypage_handler_accepts_new_formation_with_matching_catalog(self):
        self.create("user", 0)
        saved = character_inventory.stock(self.db, "user")[0]
        handler = object.__new__(account_handler.AccountHandler)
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
        with (mock.patch.object(CharacterInventoryTransaction, "formation_data",
                                return_value=[(0, 0, 41, 0, saved)]),
              mock.patch.object(account_handler.wire_protocol, "decode_signed_form", return_value=self.payload("user")),
              mock.patch.object(service, "response", return_value=b"response") as response,
              mock.patch.object(home_state.server_clock, "unix_seconds", return_value=100)):
            handler.signed_protocol_post()
        handler.respond.assert_not_called()
        handler.original_response.assert_called_once_with(b"response")
        self.assertEqual(response.call_args.args[1]["user_status"]["chara_id"], 41)
        self.assertEqual(character_inventory.stock(self.db, "user")[0]["char_id"], 41)

    def test_mypage_rejects_incomplete_character_without_writing(self):
        self.characters = definitions.load(seed_db())
        self.tutorials[0]["character_id"] = 1
        self.create("user", 0)
        incomplete = definitions.stock_character(self.characters, 1, db=seed_db())
        for field in ("em_spat", "em_cnat", "em_cnat2"):
            del incomplete["param"][field]
        encoded = json.dumps(incomplete)
        handler = object.__new__(account_handler.AccountHandler)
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
        with (mock.patch.object(CharacterInventoryTransaction, "formation_data",
                                return_value=[(0, 0, 1, 0, incomplete)]),
              mock.patch.object(account_handler.wire_protocol, "decode_signed_form", return_value=self.payload("user")),
              mock.patch.object(service, "response", return_value=b"response") as response,
              mock.patch.object(home_state.server_clock, "unix_seconds", return_value=100)):
            with self.assertLogs(level="WARNING") as logs:
                handler.signed_protocol_post()
            handler.respond.assert_called_once_with(409, {"error": "persisted home state unavailable"})
            details = json.loads(logs.output[0].split("details=", 1)[1])["formation"]
            self.assertEqual(details["projection_failure"], "invalid_character_instance")
            self.assertEqual([issue["field"] for issue in details["issues"]],
                             ["param.em_spat", "param.em_cnat", "param.em_cnat2"])
            handler.respond.reset_mock()
            handler.server.character_catalog = self.characters
            with self.assertLogs(level="WARNING"):
                handler.signed_protocol_post()
            handler.respond.assert_called_once_with(409, {"error": "persisted home state unavailable"})
        handler.original_response.assert_not_called()
        response.assert_not_called()
        self.assertEqual(json.dumps(incomplete), encoded)

    def test_draw_rejects_incomplete_definition(self):
        self.create("user", 0)
        fixtures.open_pool(self.db, "friend", [41])
        del self.characters[41]["param"]["em_spat"]
        with self.assertRaises(ValueError):
            gacha.draw(self.db, "user", 1, catalog=self.characters)
        self.assertEqual(character_inventory.count(self.db, "user"), 1)

    def test_selection_is_not_identity_and_accounts_are_isolated(self):
        for selection, character_id in enumerate((41, 73, 89)):
            user = str(selection)
            self.assertEqual(self.create(user, selection), {})
            self.assertEqual(game.player.starter_selection(self.db, user), selection)
            self.assertEqual(game.player.tutorial_character(self.db, user), character_id)
            with core.transaction(self.db, InventoryTransaction, write=False) as transaction:
                self.assertEqual(transaction.commander_experience(user), 0)
                self.assertEqual(transaction.wallet_balance(user), (1000, 100))
            self.assertEqual(character_inventory.count(self.db, user), 1)
            battle = service.tutorial_battle(self.db, self.payload(user), self.characters)
            self.assertEqual((battle["chara_id"], battle["friendChara"]["char_id"]), (selection, character_id))
            story = training.story(self.db, user, 6, -1, self.characters, self.tutorials)
            self.assertEqual(story["start_event_id"], 21 + selection)
        self.assertEqual(character_inventory.stock(self.db, "0")[0]["char_id"], 41)

    def test_retries_and_races_grant_once_and_different_selection_conflicts(self):
        # All workers share the module clock. Patch it once, until the last worker exits.
        clock = recovery.server_clock.unix_seconds
        with (mock.patch.object(recovery.server_clock, "unix_seconds", return_value=100),
              ThreadPoolExecutor(max_workers=4) as executor):
            results = executor.map(lambda _: self.create_at_current_time("user", 2), range(8))
            self.assertEqual(list(results), [{}] * 8)
        self.assertIs(recovery.server_clock.unix_seconds, clock)
        self.assertEqual(character_inventory.count(self.db, "user"), 1)
        with self.assertRaises(character_inventory.InventoryConflict):
            self.create("user", 1)
        self.assertEqual(game.player.tutorial_character(self.db, "user"), 89)
        self.assertTrue(player_fixtures.delete_save(self.db, "user"))
        self.assertIsNone(game.player.starter_selection(self.db, "user"))
        self.create("user", 1)
        self.assertEqual(game.player.tutorial_character(self.db, "user"), 73)

    def test_existing_save_does_not_depend_on_new_player_rules(self):
        self.create("user", 0)
        with mock.patch.object(character_inventory, "_initialize_player",
                               side_effect=AssertionError("retry must not read rules")):
            self.assertEqual(self.create("user", 0), {})
            with self.assertRaises(character_inventory.InventoryConflict):
                self.create("user", 1)
        with mock.patch.object(numeric_rules, "load_home_menu", side_effect=ValueError("missing rules")):
            with self.assertRaisesRegex(ValueError, "missing rules"):
                self.create("fresh", 0)
        self.assertFalse(game.player.save_exists(self.db, "fresh"))
        self.assertEqual(character_inventory.count(self.db, "user"), 1)

    def test_failed_acquisition_rolls_back_save_selection_stock_and_formation(self):
        with mock.patch.object(CharacterInventoryTransaction, "mark_inventory_initialized",
                               side_effect=RuntimeError("test interruption")):
            with self.assertRaises(RuntimeError):
                self.create("user", 0)
        self.assertFalse(game.player.save_exists(self.db, "user"))
        self.assertIsNone(game.player.starter_selection(self.db, "user"))
        with core.transaction(self.db, CommanderTransaction) as transaction:
            self.assertIsNone(transaction.commander_experience("user"))
            self.assertIsNone(transaction.wallet_balance("user"))
            self.assertIsNone(transaction.read("user"))
            self.assertIsNone(transaction.home_settings("user"))
        self.create("user", 0)
        self.assertEqual(character_inventory.count(self.db, "user"), 1)

    def test_new_save_uses_configured_resources_and_home_reads_saved_name_and_model(self):
        self.create("user", 0)
        self.create("other", 1)
        resource_rules = numeric_rules.load_recovery_rules(seed_db())
        with core.transaction(self.db, CommanderTransaction) as transaction:
            saved = transaction.read("user")
            self.assertEqual((saved[0], saved[1], saved[2], saved[3]),
                             (resource_rules["initial_stamina"], 100, resource_rules["initial_bp"], 100))
        economy = numeric_rules.load_economy_rewards(seed_db())
        self.assertEqual(home_state.menu(self.db, "user", economy)["name"], "Player")
        settings = {**numeric_rules.load_home_menu(seed_db())["initial_settings"], "bgno": 7}
        home_fixtures.save_settings(self.db, "user", "Chosen name", settings)
        self.create("user", 0)
        menu = home_state.menu(self.db, "user", economy)
        self.assertEqual((menu["name"], menu["bgno"], menu["btn"], menu["dscr"]),
                         ("Chosen name", 7, [], []))
        self.assertEqual(menu["pp"][0]["iImageNo"], self.characters[41]["param"]["model_id"])
        self.assertEqual([slot["iImageNo"] for slot in menu["pp"][1:]], [-1] * 4)
        adjusted = {"restaurant": {"gauge_thresholds": [90, 70, 50, 30, 10, 0]}}
        self.assertEqual(home_state.menu(self.db, "user", adjusted)["gauge_red_white_limit"], 90)
        self.assertEqual(home_state.menu(self.db, "other", economy)["name"], "Player")
        commander_rules = numeric_rules.load_commander_progression(seed_db())
        tutorial.consume_bp(self.db, "user", commander_rules, resource_rules, now=100)
        self.create("user", 0)
        self.assertEqual(home_fixtures.project(
            self.db, "user", commander_rules, resource_rules, now=100)["user_status"]["bp"], 2)

    def test_new_save_uses_editable_initial_display_name(self):
        rules = {**numeric_rules.load_home_menu(seed_db()), "initial_display_name": "Configured name"}
        with mock.patch.object(numeric_rules, "load_home_menu", return_value=rules):
            self.create("user", 0)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            self.assertEqual(transaction.home_settings("user")[0], "Configured name")

    def test_home_initializes_only_null_name_from_editable_rules_and_reads_it_back(self):
        self.create("user", 0)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            old = transaction.home_settings("user")
            transaction.update_home_settings("user", None, *old[1:])
        rules = definition_database.read_rules(self.db, "home_menu_rules")
        rules["initial_display_name"] = "Configured name"
        definition_fixtures.save_rules(self.db, "home_menu_rules", rules)
        economy = numeric_rules.load_economy_rewards(seed_db())
        with mock.patch.object(core, "connect", wraps=core.connect) as lease:
            self.assertEqual(home_state.menu(self.db, "user", economy)["name"], "Configured name")
            lease.assert_called_once_with(self.db)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            self.assertEqual(transaction.home_settings("user"), ("Configured name", *old[1:]))
        with mock.patch.object(CommanderTransaction, "initialize_home_display_name",
                               side_effect=AssertionError("existing name must not be updated")):
            self.assertTrue(home_state.initialize_display_name(self.db, "user", "Player"))
            self.assertEqual(home_state.menu(self.db, "user", economy)["name"], "Configured name")

    def _assert_invalid_settings_preserved(self, economy, invalid_settings):
        for operation in (lambda: home_state.menu(self.db, "user", economy),
                          lambda: home_state.initialize_display_name(self.db, "user", "Player")):
            with self.assertRaises(ValueError):
                operation()
            with core.transaction(self.db, CommanderTransaction) as transaction:
                self.assertEqual(transaction.home_settings("user"),
                                 (None, invalid_settings))

    def test_home_name_validation_and_persistence_failures_leave_null_name_unchanged(self):
        self.create("user", 0)
        economy = numeric_rules.load_economy_rewards(seed_db())
        with core.transaction(self.db, CommanderTransaction) as transaction:
            old = transaction.home_settings("user")
        for invalid_settings in ({**old[1], "bgno": -1}, {**old[1], "reduced_flag": 2}):
            with self.subTest(settings=invalid_settings):
                with core.transaction(self.db, CommanderTransaction) as transaction:
                    transaction.update_home_settings("user", None, invalid_settings)
                self._assert_invalid_settings_preserved(economy, invalid_settings)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            transaction.update_home_settings("user", None, *old[1:])
        invalid_rules = {**numeric_rules.load_home_menu(seed_db()), "initial_display_name": ""}
        with mock.patch.object(numeric_rules, "load_home_menu", return_value=invalid_rules):
            with self.assertRaises(ValueError):
                home_state.menu(self.db, "user", economy)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            self.assertEqual(transaction.home_settings("user"), (None, *old[1:]))
        with mock.patch.object(character_inventory, "home_party_from_equipment",
                               side_effect=LookupError("formation unavailable")):
            with self.assertRaisesRegex(LookupError, "formation unavailable"):
                home_state.menu(self.db, "user", economy)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            self.assertEqual(transaction.home_settings("user"), (None, *old[1:]))
        original_read = CommanderTransaction.home_settings

        def fail_readback(transaction, user_id):
            row = original_read(transaction, user_id)
            if row[0] is not None:
                raise RuntimeError("readback interrupted")
            return row

        with mock.patch.object(CommanderTransaction, "home_settings", fail_readback):
            with self.assertRaisesRegex(RuntimeError, "readback interrupted"):
                home_state.menu(self.db, "user", economy)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            self.assertEqual(transaction.home_settings("user"), (None, *old[1:]))

    def test_concurrent_home_and_custom_name_write_preserve_custom_name(self):
        self.create("user", 0)
        settings = numeric_rules.load_home_menu(seed_db())["initial_settings"]
        economy = numeric_rules.load_economy_rewards(seed_db())
        with core.transaction(self.db, CommanderTransaction) as transaction:
            old = transaction.home_settings("user")
            transaction.update_home_settings("user", None, *old[1:])
        with ThreadPoolExecutor(max_workers=2) as executor:
            home = executor.submit(home_state.menu, self.db, "user", economy)
            custom = executor.submit(home_fixtures.save_settings, self.db, "user", "Custom name", settings)
            self.assertIn(home.result()["name"], ("Player", "Custom name"))
            custom.result()
        self.assertTrue(home_state.initialize_display_name(self.db, "user", "Player"))
        self.assertEqual(home_state.menu(self.db, "user", economy)["name"], "Custom name")
        with core.transaction(self.db, CommanderTransaction) as transaction:
            self.assertEqual(transaction.home_settings("user")[0], "Custom name")

    def test_missing_mapping_never_becomes_a_default_or_inventory_grant(self):
        with self.assertRaises(LookupError):
            service.save_request(self.db, service.SAVE_CREATE_PATH, {
                "user_id": "user", "character_id": 0, "inviteCode": ""}, self.characters)
        self.assertFalse(game.player.save_exists(self.db, "user"))
        player_fixtures.create_save(self.db, "legacy", 41)
        with core.transaction(self.db, InventoryTransaction, write=False) as transaction:
            self.assertIsNone(transaction.commander_experience("legacy"))
        self.assertFalse(character_inventory.starter_inventory_initialized(self.db, "legacy"))
        self.assertEqual(character_inventory.count(self.db, "legacy"), 0)
        with self.assertRaises(LookupError):
            service.character_list({"chara_id_list": "[1]"}, self.characters)
        self.assertIsNone(service.character_list({"chara_id_list": "[1]"}, None))
        self.create("user", 0)
        with self.assertRaises(LookupError):
            training.story(self.db, "user", 9, -1, self.characters, self.tutorials)

    def test_commander_experience_is_unbounded_transactional_and_isolated(self):
        self.create("user", 0)
        self.create("other", 1)
        value = 2 ** 100
        with core.transaction(self.db, InventoryTransaction) as transaction:
            transaction.save_commander_experience("user", value)
        with core.transaction(self.db, InventoryTransaction, write=False) as transaction:
            self.assertEqual(transaction.commander_experience("user"), value)
            self.assertEqual(transaction.commander_experience("other"), 0)
        with self.assertRaises(RuntimeError):
            with core.transaction(self.db, InventoryTransaction) as transaction:
                transaction.save_commander_experience("user", value + 1)
                raise RuntimeError("cancel")
        with core.transaction(self.db, InventoryTransaction, write=False) as transaction:
            self.assertEqual(transaction.commander_experience("user"), value)
        with core.transaction(self.db, InventoryTransaction) as transaction:
            with self.assertRaises(LookupError):
                transaction.save_commander_experience("missing", 1)
        self.assertTrue(player_fixtures.delete_save(self.db, "user"))
        with core.transaction(self.db, InventoryTransaction, write=False) as transaction:
            self.assertIsNone(transaction.commander_experience("user"))
            self.assertEqual(transaction.commander_experience("other"), 0)

    def test_commander_award_and_recovery_cap_share_one_transaction(self):
        self.create("user", 0)
        player_fixtures.mark_tutorial_complete(self.db, "user")
        commander_rules = numeric_rules.load_commander_progression(seed_db())
        resource_rules = numeric_rules.load_recovery_rules(seed_db())
        old = commander_state.recovery_rules(1, resource_rules)
        home_fixtures.update_recovery(self.db, "user", old, resource="stamina", amount=10, now=100)
        with self.assertRaises(RuntimeError):
            with core.transaction(self.db, CommanderTransaction) as transaction:
                updated = commander_state.award_in_transaction(
                    transaction, "user", 365, commander_rules, resource_rules, now=250)
                self.assertEqual(updated.level, 4)
                raise RuntimeError("reward failed")
        with core.transaction(self.db, InventoryTransaction, write=False) as transaction:
            self.assertEqual(transaction.commander_experience("user"), 0)
        self.assertEqual(home_fixtures.update_recovery(self.db, "user", old, now=250)["stamina"], 5)
        with core.transaction(self.db, CommanderTransaction) as transaction:
            updated = commander_state.award_in_transaction(
                transaction, "user", 365, commander_rules, resource_rules, now=250)
            self.assertEqual((updated.level, updated.experience), (4, 365))
        new = commander_state.recovery_rules(4, resource_rules)
        state = home_fixtures.update_recovery(self.db, "user", new, now=250)
        self.assertEqual((state["stamina"], state["stamina_max"], state["stamina_next"], state["bp_max"]),
                         (5, 16, 30, 3))

    def test_replay_returns_actual_character_without_mutating_any_inventory(self):
        add_tutorial_soldiers(self.characters)
        self.create("user", 0)
        payload = {**self.payload("user"), "select_chara_no": 2}
        replay = service.tutorial_replay(payload, self.characters, self.tutorials, db=self.db)
        self.assertEqual(replay["firstTeamList"], [0, 1, 2, 3, 4])
        self.assertEqual([slot["char_id"] for slot in replay["stockCharaList"]], [89, 25, 29, 33, 37])
        self.assertEqual(character_inventory.stock(self.db, "user")[0]["char_id"], 41)
        self.assertEqual(game.player.starter_selection(self.db, "user"), 0)
        payload["select_chara_no"] = True
        with self.assertRaises(ValueError):
            service.tutorial_replay(payload, self.characters, self.tutorials, db=self.db)

    @mock.patch("client.signed_dispatch.OPEN_PATHS", service.IMPLEMENTED_POST_PATHS)
    def test_isolated_signed_routes_and_missing_mapping(self):
        add_tutorial_soldiers(self.characters)
        config = (b"example-cipher", b"example-signature", 63000)

        def request(path, payload, tutorials):
            plaintext = json.dumps(payload, separators=(",", ":"))
            encrypted = base64.b64encode(wire_protocol.transform(plaintext.encode(), config[0])).decode()
            body = urlencode({"data": encrypted, "signature": wire_protocol.sign(plaintext, config[1])}).encode()
            handler = object.__new__(account_handler.AccountHandler)
            handler.path = path
            handler.headers = Message()
            handler.headers["Content-Length"] = str(len(body))
            handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
            handler.rfile, handler.wfile = io.BytesIO(body), io.BytesIO()
            handler.server = SimpleNamespace(db=self.db, original_config=config,
                                             character_catalog=self.characters,
                                             tutorial_definitions=tutorials)
            handler.signed_protocol_available = mock.Mock(return_value=True)
            handler.send_response, handler.send_header = mock.Mock(), mock.Mock()
            handler.end_headers, handler.respond = mock.Mock(), mock.Mock()
            account_handler.AccountHandler.do_POST(handler)
            return handler

        payload = self.payload("user")
        bill_path = "/~app03/v63000/create_bill_item.php"
        bill = {**payload, "sale_id": 0, "quantity": 1, "sub_id": -1}
        request(bill_path, bill, self.tutorials).respond.assert_called_once_with(
            409, {"error": "save unavailable"})
        player_fixtures.create_save(self.db, "buyer", 1)
        bill["user_id"] = "buyer"
        for invalid in ({**payload, "user_id": "buyer"}, {**bill, "quantity": 0}, {**bill, "sale_id": True},
                        {**bill, "sub_id": 2 ** 31}, {**bill, "user_id": ""}):
            request(bill_path, invalid, self.tutorials).respond.assert_called_once_with(
                400, {"error": "invalid request"})
        self.assertFalse(game.player.save_exists(self.db, "user"))
        missing = request(service.SAVE_CREATE_PATH,
                          {**payload, "character_id": 2, "inviteCode": ""}, None)
        missing.respond.assert_called_once_with(503, {"error": "character or tutorial definition unavailable"})
        self.assertFalse(game.player.save_exists(self.db, "user"))
        stage_path = "/~app03/v63000/request_mypage_stage.php"
        friend_path = "/~app03/v63000/request_friend_top.php"
        identity = {key: payload[key] for key in ("session_id", "user_id", "device_id")}
        request(friend_path, identity, self.tutorials).respond.assert_called_once_with(
            409, {"error": "save unavailable"})
        request(friend_path, {**identity, "device_id": ""}, self.tutorials).respond.assert_called_once_with(
            400, {"error": "invalid request"})
        stage = {**payload, "adv_event_mode": False}
        request(stage_path, stage, self.tutorials).respond.assert_called_once_with(
            409, {"error": "save unavailable"})
        self.assertFalse(game.player.save_exists(self.db, "user"))
        created = request(service.SAVE_CREATE_PATH,
                          {**payload, "character_id": 2, "inviteCode": ""}, self.tutorials)
        created.send_response.assert_called_once_with(200)
        player_fixtures.create_save(self.db, "sender", 1)
        for expected_count in (0, 1):
            if expected_count:
                player_fixtures.add_pending_friend_request(self.db, "sender", "user")
            handler = request(friend_path, identity, self.tutorials)
            handler.send_response.assert_called_once_with(200)
            decoded = wire_protocol.transform(base64.b64decode(handler.wfile.getvalue()), config[0]).decode()
            signature, header, body = decoded.split("\n", 2)
            self.assertEqual(signature, wire_protocol.sign(header + "\n" + body, config[1]))
            self.assertEqual(json.loads(header)["id"], 0)
            self.assertEqual(json.loads(body), {"num_friend_request": expected_count})
        for cam, adv in ((False, False), (True, False), (False, True), (True, True)):
            with self.subTest(cam=cam, adv=adv):
                handler = request(stage_path, {**stage, "cam_mode": cam, "adv_event_mode": adv},
                                  self.tutorials)
                handler.send_response.assert_called_once_with(200)
                decoded = wire_protocol.transform(base64.b64decode(handler.wfile.getvalue()), config[0])
                self.assertEqual(json.loads(decoded.split(b"\n", 2)[2]), {
                    "stage_array": [], "survival_info": None, "grace_road_info": None})
        for invalid in (payload, {**stage, "cam_mode": 0}, {**stage, "adv_event_mode": "false"},
                        {**stage, "session_id": ""}):
            request(stage_path, invalid, self.tutorials).respond.assert_called_once_with(
                400, {"error": "invalid request"})
        for path, expected in ((service.TUTORIAL_BATTLE_PATH, ("chara_id", 2)),
                               (service.ADV_PART_PATH, ("start_event_id", 23)),
                               (service.TUTORIAL_CHARACTER_PATH, ("firstTeamList", [0, 1, 2, 3, 4]))):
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
        with core.transaction(self.db, CommanderTransaction) as transaction:
            commander_state.award_in_transaction(
                transaction, "user", 100, numeric_rules.load_commander_progression(seed_db()),
                numeric_rules.load_recovery_rules(seed_db()))
        handler = request(service.MY_PAGE_PATH, payload, self.tutorials)
        handler.send_response.assert_called_once_with(200)
        plaintext = wire_protocol.transform(base64.b64decode(handler.wfile.getvalue()), config[0]).decode()
        home = json.loads(plaintext.split("\n", 2)[2])
        self.assertEqual(home["num_friend_request"], 1)
        startup = request(service.ASSET_UPDATE_PATH, payload, self.tutorials)
        startup.send_response.assert_called_once_with(200)
        plaintext = wire_protocol.transform(base64.b64decode(startup.wfile.getvalue()), config[0]).decode()
        limits = json.loads(plaintext.split("\n", 2)[2])
        status = home["user_status"]
        self.assertGreater(limits["val06"], 0)
        self.assertGreaterEqual(status["storage"], home["numStockChara"])
        self.assertLessEqual(status["storage"] + 50, limits["val05"])
        self.assertGreater(status["evo_item_max"], 0)
        self.assertLess(status["evo_item_max"], limits["val07"])
        self.assertEqual((home["user_status"]["lv"], home["user_status"]["exp"],
                          home["user_status"]["ryo"], home["user_status"]["bp_max"]), (2, 100, 1000, 3))
        self.assertEqual((home["lv_status"]["pl_maxconsumption"], home["numEquipTable"],
                          home["numStockChara"]), (15, 20, 1))
        initial_home = request(service.HOME_PARAM_PATH, {**payload, "vc": "63000"}, self.tutorials)
        initial_home.send_response.assert_called_once_with(200)
        plaintext = wire_protocol.transform(base64.b64decode(initial_home.wfile.getvalue()), config[0]).decode()
        self.assertEqual(json.loads(plaintext.split("\n", 2)[2])["name"], "Player")
        settings = numeric_rules.load_home_menu(seed_db())["initial_settings"]
        home_fixtures.save_settings(self.db, "user", "Stored player", settings)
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
        self.assertEqual(json.loads(plaintext.split("\n", 2)[2])["user_status"]["bp"], 5)
        update_name = request(service.UPDATE_DISPLAY_NAME_PATH, payload, self.tutorials)
        update_name.send_response.assert_called_once_with(200)
        boss = {**payload, "damage": 10, "medal_boost_rate": 1.0}
        result = service.boss_result(self.db, boss)
        self.assertEqual(result["now_bp"], 5)
        self.assertEqual(result["lv_param"], [dict(pl_lv=2, pl_nextexp=220, pl_maxconsumption=15,
                                                   pl_maxcost=51, pl_maxfriend=50)])
        play = request(service.ADV_PLAY_FLAG_PATH, {**payload, "event_type": 0}, self.tutorials)
        play.send_response.assert_called_once_with(200)
        self.assertEqual(game.player.played_story_events(self.db, "user"), [(6, 0)])
        bad_play = request(service.ADV_PLAY_FLAG_PATH,
                           {**payload, "adv_part_id": 1, "event_type": 0}, self.tutorials)
        bad_play.respond.assert_called_once_with(404, {"error": "not found"})
        handler = request(service.CHARACTER_COLLECTION_PATH, payload, self.tutorials)
        handler.send_response.assert_called_once_with(200)
        plaintext = wire_protocol.transform(base64.b64decode(handler.wfile.getvalue()), config[0]).decode()
        entries = json.loads(plaintext.split("\n", 2)[2])["chara_array"]
        self.assertEqual([entry["param"]["em_id"] for entry in entries], [89])
        self.assertTrue(entries[0]["got_flag"] and entries[0]["find_flag"])
        self.assertEqual(character_inventory.count(self.db, "user"), 1)


if __name__ == "__main__":
    unittest.main()
