import copy
import tempfile
import unittest

from tests import definition_fixtures
from tests.fixtures import replace_catalog
from tests.mysql_instance import seed_db, test_db
from game import character_detail
from database import definitions as definition_database
from game import skill_definitions


class SkillDefinitionTests(unittest.TestCase):
    def setUp(self):
        skills, effects, self.indexes = definition_database.read_skill_library(
            seed_db())
        self.special_id = 2002
        self.skill_id = 2000
        ids = (self.special_id, self.skill_id)
        self.skills = [next(row for row in skills if row["id"] == i) for i in ids]
        self.effects = [next(row for row in effects if row["id"] == i) for i in ids]

    def test_skill_library_loads_without_any_character_data_and_expands_independent_copies(self):
        before = copy.deepcopy((self.skills, self.effects))
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            replace_catalog(path, ([], [], self.skills, self.effects, [], [], {}), self.indexes)
            catalog = definition_fixtures.load_skills(path)
        special = catalog[self.special_id]["param"]
        skill = catalog[self.skill_id]["param"]
        character_detail._parameters(special, character_detail.SPECIAL_STRINGS,
                                     character_detail.SPECIAL_INTS)
        character_detail._parameters(skill, character_detail.SKILL_STRINGS,
                                     character_detail.SKILL_INTS, character_detail.SKILL_NUMBERS)
        skill["em_cnat_red"] = 200.0
        self.assertEqual((self.skills, self.effects), before)
        self.skills.append({**self.skills[1], "id": 99, "name": "Independent skill"})
        with self.assertRaisesRegex(ValueError, "must own its effect"):
            skill_definitions.parse(self.skills, self.effects, self.indexes)
        self.skills[-1]["effect_id"] = 99
        self.effects.append({**self.effects[1], "id": 99})
        catalog = skill_definitions.parse(self.skills, self.effects, self.indexes)
        catalog[99]["param"]["em_cnat_red"] = 200.0
        self.assertEqual(catalog[self.skill_id]["param"]["em_cnat_red"], 1.0)

    def test_unknown_effect_and_kind_mismatch_are_explicit_even_for_unreferenced_skills(self):
        self.skills.append({**self.skills[1], "id": 99, "effect_id": 998})
        with self.assertRaisesRegex(ValueError, "skill_id=99 effect_id=998"):
            skill_definitions.parse(self.skills, self.effects, self.indexes)
        self.skills[-1]["effect_id"] = self.special_id
        with self.assertRaisesRegex(ValueError, f"kind mismatch: skill_id=99 effect_id={self.special_id}"):
            skill_definitions.parse(self.skills, self.effects, self.indexes)

    def test_effect_index_values_are_validated_without_startup_warnings(self):
        for field, raw in (
                ("em_cnattypeid", 0), ("em_cnattypeid", 1),
                ("em_cnattypeid", 127), ("em_cnattypeid", 10000),
                ("em_geo", 0), ("em_geo", 1), ("em_geo", 20)):
            effects = copy.deepcopy(self.effects)
            effects[0]["param"]["em_geo"] = 1
            effects[1]["param"]["em_cnattypeid"] = 1
            effect = effects[1] if field == "em_cnattypeid" else effects[0]
            effect["param"][field] = raw
            with self.subTest(field=field, raw=raw), self.assertNoLogs(level="WARNING"):
                result = skill_definitions.parse(self.skills, effects, self.indexes)
                self.assertEqual(result[effect["id"]]["param"][field], raw)

    def test_bundled_template_skill_library_holds_only_valid_indexes_without_orphans(self):
        skills, effects, indexes = definition_database.read_skill_library(
            seed_db())
        skill_network = {index + 1 for index in indexes["skill"]}
        special_network = {index + 1 for index in indexes["special"]}
        # 原资料明确写「なし」的武将没有拼图形状，四个效果字段均为零。
        no_shape = {row["effect_id"] for row in skills if row["kind"] == "special" and row["name"] == "なし"}
        for effect in effects:
            raw = effect["param"]["em_cnattypeid" if effect["kind"] == "skill" else "em_geo"]
            with self.subTest(effect=effect["id"], kind=effect["kind"]):
                if effect["kind"] == "skill":
                    self.assertIn(raw, skill_network | {10000})
                elif effect["id"] in no_shape:
                    self.assertEqual(effect["param"], dict.fromkeys(character_detail.SPECIAL_INTS, 0))
                else:
                    self.assertIn(raw, special_network)
        self.assertEqual({row["effect_id"] for row in skills}, {row["id"] for row in effects})
        self.assertFalse(any(row["name"] in ("Default skill", "Default special") for row in skills))
        with self.assertNoLogs(level="INFO"):
            library = skill_definitions.parse(skills, effects, indexes)
        self.assertEqual({row["id"] for row in skills}, set(library))

    def test_all_recovered_indexes_encode_to_complete_client_parameters(self):
        indexes = skill_definitions.type_indexes(self.indexes)
        library = skill_definitions.parse(self.skills, self.effects, self.indexes)
        for kind, skill_id, field in (("skill", self.skill_id, "em_cnattypeid"),
                                      ("special", self.special_id, "em_geo")):
            param = dict(library[skill_id]["param"])
            del param[field]
            for index in indexes[kind]:
                result = skill_definitions.typed_parameter(
                    {"type_index": index, "param": param}, kind, indexes)
                self.assertEqual(result[field], index + 1)
            result = skill_definitions.typed_parameter(
                {"type_index": None, "param": param}, kind, indexes)
            self.assertEqual(result[field], 0)

    def test_indexed_parameters_reject_unknown_types_and_invalid_protocol_fields(self):
        indexes = skill_definitions.type_indexes(self.indexes)
        library = skill_definitions.parse(self.skills, self.effects, self.indexes)
        param = dict(library[self.skill_id]["param"])
        del param["em_cnattypeid"]
        for reference in (
                {"type_index": 127, "param": param},
                {"type_index": True, "param": param},
                {"type_index": -1, "param": param},
                {"type_index": 0, "param": {**param, "em_cnattypeid": 2}},
                {"type_index": 0, "param": {**param, "em_cnat_cf": float("nan")}},
                {"type_index": 0, "param": {key: value for key, value in param.items()
                                            if key != "em_cnatname"}},
                {"type_index": 0, "param": param, "extra": 1}):
            with self.subTest(reference=reference), self.assertRaises(ValueError):
                skill_definitions.typed_parameter(reference, "skill", indexes)
        special = dict(library[self.special_id]["param"])
        del special["em_geo"]
        with self.assertRaisesRegex(ValueError, "unknown special type index"):
            skill_definitions.typed_parameter({"type_index": 20, "param": special}, "special", indexes)

    def test_duplicate_invalid_ids_and_nonstring_business_fields_are_rejected(self):
        for change in ("skill_duplicate", "effect_duplicate", "boolean_id", "negative_id",
                       "nonstring_name", "nonstring_description"):
            skills, effects = copy.deepcopy((self.skills, self.effects))
            if change == "skill_duplicate":
                skills.append(copy.deepcopy(skills[0]))
            elif change == "effect_duplicate":
                effects.append(copy.deepcopy(effects[0]))
            elif change == "boolean_id":
                skills[0]["id"] = True
            elif change == "negative_id":
                effects[0]["id"] = -1
            else:
                skills[0]["name" if change == "nonstring_name" else "description"] = None
            with self.subTest(change=change), self.assertRaises(ValueError):
                skill_definitions.parse(skills, effects, self.indexes)

    def test_all_effects_validate_field_shape_types_and_finiteness_before_character_resolution(self):
        for change in ("missing_special", "fractional_int", "boolean_double", "nan", "extra"):
            effects = copy.deepcopy(self.effects)
            effects.append({**copy.deepcopy(effects[1]), "id": 99})
            if change == "missing_special":
                del effects[0]["param"]["em_geo"]
            elif change == "fractional_int":
                effects[-1]["param"]["em_cnat_ci"] = 0.5
            elif change == "boolean_double":
                effects[-1]["param"]["em_cnat_cf"] = True
            elif change == "nan":
                effects[-1]["param"]["em_cnat_cf"] = float("nan")
            else:
                effects[-1]["param"]["comment"] = "not protocol data"
            with self.subTest(change=change), self.assertRaises(ValueError):
                skill_definitions.parse(self.skills, effects, self.indexes)
