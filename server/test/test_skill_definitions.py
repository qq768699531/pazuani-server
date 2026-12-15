import copy
import json
import tempfile
import unittest
from pathlib import Path

import character_definitions
import character_detail
import skill_definitions


class SkillDefinitionTests(unittest.TestCase):
    def setUp(self):
        root = character_definitions.DEFAULT_CATALOG
        self.skills = json.loads((root / "skills.json").read_text(encoding="utf-8"))
        self.effects = json.loads((root / "skill_effects.json").read_text(encoding="utf-8"))

    def test_skill_library_loads_without_any_character_data_and_expands_independent_copies(self):
        before = copy.deepcopy((self.skills, self.effects))
        with tempfile.TemporaryDirectory() as directory:
            for name, rows in (("skills.json", self.skills), ("skill_effects.json", self.effects)):
                Path(directory, name).write_text(json.dumps(rows), encoding="utf-8")
            catalog = skill_definitions.load(directory)
        special = catalog[1]["param"]
        skill = catalog[2]["param"]
        character_detail._parameters(special, character_detail.SPECIAL_STRINGS,
                                     character_detail.SPECIAL_INTS)
        character_detail._parameters(skill, character_detail.SKILL_STRINGS,
                                     character_detail.SKILL_INTS, character_detail.SKILL_NUMBERS)
        skill["em_cnat_red"] = 200.0
        self.assertEqual((self.skills, self.effects), before)
        self.skills.append({**self.skills[1], "id": 99, "name": "Independent skill"})
        catalog = skill_definitions.parse(self.skills, self.effects)
        catalog[99]["param"]["em_cnat_red"] = 200.0
        self.assertEqual(catalog[2]["param"]["em_cnat_red"], 1.0)

    def test_unknown_effect_and_kind_mismatch_are_explicit_even_for_unreferenced_skills(self):
        self.skills.append({**self.skills[1], "id": 99, "effect_id": 998})
        with self.assertRaisesRegex(ValueError, "skill_id=99 effect_id=998"):
            skill_definitions.parse(self.skills, self.effects)
        self.skills[-1]["effect_id"] = 1
        with self.assertRaisesRegex(ValueError, "kind mismatch: skill_id=99 effect_id=1"):
            skill_definitions.parse(self.skills, self.effects)

    def test_client_skill_and_special_indexes_are_checked_separately(self):
        for field, raw, known in (
                ("em_cnattypeid", 0, True), ("em_cnattypeid", 1, True),
                ("em_cnattypeid", 127, True), ("em_cnattypeid", 128, False),
                ("em_cnattypeid", 10000, True),
                ("em_geo", 0, True), ("em_geo", 1, True),
                ("em_geo", 20, True), ("em_geo", 21, False)):
            effects = copy.deepcopy(self.effects)
            effects[0]["param"]["em_geo"] = 1
            effects[1]["param"]["em_cnattypeid"] = 1
            effect = effects[1] if field == "em_cnattypeid" else effects[0]
            effect["param"][field] = raw
            with self.subTest(field=field, raw=raw):
                if known:
                    with self.assertNoLogs(level="WARNING"):
                        result = skill_definitions.parse(self.skills, effects)
                else:
                    with self.assertLogs(level="WARNING") as logs:
                        result = skill_definitions.parse(self.skills, effects)
                    self.assertIn(f"'{effect['kind']}', {raw}", logs.output[0])
                self.assertEqual(result[effect["id"]]["param"][field], raw)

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
                skill_definitions.parse(skills, effects)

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
                skill_definitions.parse(self.skills, effects)
