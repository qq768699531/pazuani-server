import json
import os
import tempfile
import unittest

import numeric_rules


class NumericRulesTests(unittest.TestCase):
    def test_domain_files_contain_data_only_and_load_separately(self):
        commander = numeric_rules.load_commander_progression()
        self.assertEqual((commander["initial_level"], commander["initial_total_experience"]),
                         (1, 0))
        self.assertEqual(commander["experience_formula"], {
            "base": 100, "linear": 20, "quadratic": 1,
        })
        self.assertNotIn("max_level", commander)
        self.assertNotIn("level_cap", commander)
        character = numeric_rules.load_character_progression()
        self.assertNotIn("base_max_level", character)
        self.assertEqual(character["experience_formula"], {
            "base": 100, "linear": 10, "quadratic": 1,
        })
        self.assertEqual(character["attribute_growth_basis_points_per_level"], 100)
        self.assertNotIn("initial_attributes", character)
        recovery = numeric_rules.load_recovery_rules()
        self.assertEqual(recovery["stamina_cap_formula"], {
            "base": 100, "per_commander_level": 1,
        })
        self.assertEqual(numeric_rules.stamina_cap_for_commander_level(1, recovery), 100)
        self.assertEqual(numeric_rules.stamina_cap_for_commander_level(100, recovery), 199)
        self.assertEqual(recovery["bp_cap"], 3)
        economy = numeric_rules.load_economy_rewards()
        self.assertEqual((economy["initial_money"], economy["initial_anitama"]), (1000, 100))
        boss = numeric_rules.load_boss_combat()
        self.assertEqual(boss["encounter_overrides"], {})
        home = numeric_rules.load_home_menu()

        self.assertEqual(home["initial_display_name"], "Player")
        for domain in (commander, character, recovery, economy, boss, home["initial_settings"]):
            self.assertTrue(all(not isinstance(value, str) for value in self._values(domain)))

    @staticmethod
    def _values(value):
        if isinstance(value, dict) or hasattr(value, "items"):
            return [item for pair in value.items() for item in pair[1:2]] + [
                nested for child in value.values() for nested in NumericRulesTests._values(child)
            ]
        if isinstance(value, (tuple, list)):
            return [nested for child in value for nested in NumericRulesTests._values(child)]
        return [value]

    def test_loaded_rules_are_immutable(self):
        rules = numeric_rules.load_commander_progression()
        with self.assertRaises(TypeError):
            rules["initial_level"] = 2
        with self.assertRaises(TypeError):
            rules["experience_formula"]["base"] = 1

    def test_home_settings_reject_unsafe_background_and_flag_values(self):
        settings = numeric_rules.load_home_menu()["initial_settings"]
        for key, value in (("bgno", 10), ("bgno", -1), ("neko", True),
                           ("fpno", 2), ("reduced_flag", 2), ("msn", -1)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                numeric_rules.validate_home_settings({**settings, key: value})
        with self.assertRaises(TypeError):
            settings["bgno"] = 1

    def test_initial_display_name_is_validated_when_loading_home_rules(self):
        data = {"initial_display_name": "Player",
                "initial_settings": dict(numeric_rules.load_home_menu()["initial_settings"])}
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "home.json")
            for name in ("", " ", "bad\nname", "a" * 257, None):
                with self.subTest(name=name):
                    with open(path, "w", encoding="utf-8") as file:
                        json.dump({**data, "initial_display_name": name}, file)
                    with self.assertRaises(ValueError):
                        numeric_rules.load_home_menu(path)

    def test_commander_progression_is_uncapped_and_uses_its_own_formula(self):
        rules = numeric_rules.load_commander_progression()
        formula = rules["experience_formula"]
        level_101_xp = numeric_rules.commander_cumulative_experience_for_level(101, formula)
        self.assertEqual(numeric_rules.commander_level_for_total_experience(
            level_101_xp, formula), 101)
        self.assertEqual(numeric_rules.commander_level_for_total_experience(
            level_101_xp - 1, formula), 100)

        before = numeric_rules.commander_cumulative_experience_for_level(100, formula)
        after = numeric_rules.commander_cumulative_experience_for_level(104, formula)
        granted_total = numeric_rules.add_total_experience(before, after - before)
        self.assertEqual(numeric_rules.commander_level_for_total_experience(
            granted_total, formula), 104)
        self.assertEqual(numeric_rules.commander_experience_required(
            103, formula), 100 + 20 * 102 + 102 ** 2)

    def test_experience_boundaries_and_overflow_are_explicit(self):
        rules = numeric_rules.load_commander_progression()
        formula = rules["experience_formula"]
        self.assertEqual(numeric_rules.commander_cumulative_experience_for_level(
            1, formula), 0)
        self.assertEqual(numeric_rules.commander_level_for_total_experience(0, formula), 1)
        with self.assertRaises(OverflowError):
            numeric_rules.commander_cumulative_experience_for_level(
                numeric_rules.MAX_CLIENT_INT, formula)
        with self.assertRaises(OverflowError):
            numeric_rules.add_total_experience(numeric_rules.MAX_CLIENT_INT, 1)
        self.assertGreater(numeric_rules.commander_level_for_total_experience(
            numeric_rules.MAX_CLIENT_INT, formula), 100)
        for invalid in (-1, numeric_rules.MAX_CLIENT_INT + 1, True):
            with self.subTest(total_experience=invalid), self.assertRaises(ValueError):
                numeric_rules.commander_level_for_total_experience(invalid, formula)

    def test_commander_formula_has_no_configured_or_implementation_level_cap(self):
        high_level = 10 ** 100
        flat_cost = {"base": 7, "linear": 0, "quadratic": 0}
        self.assertEqual(numeric_rules.commander_experience_required(high_level, flat_cost), 7)
        with self.assertRaises(OverflowError):
            numeric_rules.commander_experience_required(
                high_level, formula={"base": 1, "linear": 0, "quadratic": 1})
        with self.assertRaises(OverflowError):
            numeric_rules.commander_cumulative_experience_for_level(high_level, flat_cost)
        self.assertNotIn("level_cap", numeric_rules.load_commander_progression())

    def test_character_progression_has_its_own_cap_formula_and_growth(self):
        progression = numeric_rules.load_character_progression()
        self.assertEqual(numeric_rules.character_max_level(progression, 120), 120)
        self.assertEqual(numeric_rules.character_max_level(progression, 120, 4), 160)
        self.assertEqual(numeric_rules.character_cumulative_experience_for_level(
            2, progression, 120), 100)
        self.assertEqual(numeric_rules.character_level_for_total_experience(
            0, progression, 120), 1)
        cap_exp = numeric_rules.character_cumulative_experience_for_level(
            120, progression, 120)
        self.assertEqual(numeric_rules.character_level_for_total_experience(
            cap_exp, progression, 120), 120)
        self.assertEqual(numeric_rules.character_level_for_total_experience(
            cap_exp + 1, progression, 120), 120)
        self.assertEqual(numeric_rules.character_level_for_total_experience(
            numeric_rules.MAX_CLIENT_INT, progression, 120), 120)
        with self.assertRaises(ValueError):
            numeric_rules.character_experience_required(120, progression, 120)
        with self.assertRaises(ValueError):
            numeric_rules.character_cumulative_experience_for_level(121, progression, 120)
        tier_four_cap_xp = numeric_rules.character_cumulative_experience_for_level(
            160, progression, 120, breakthrough_tier=4)
        self.assertEqual(numeric_rules.character_level_for_total_experience(
            tier_four_cap_xp, progression, 120, breakthrough_tier=4), 160)
        base_attributes = {"hp": 100, "attack": 100, "recovery": 100}
        self.assertEqual(numeric_rules.character_attributes(
            1, progression, 120, base_attributes), {
            "hp": 100, "attack": 100, "recovery": 100,
        })
        self.assertEqual(numeric_rules.character_attributes(
            1, progression, 120, base_attributes,
            breakthrough_tier=1, reinforcement_rank=1), {
                "hp": 110, "attack": 110, "recovery": 110,
            })
        self.assertEqual(numeric_rules.character_attributes(
            1, progression, 120, {"hp": 90, "attack": 140, "recovery": 50}), {
                "hp": 90, "attack": 140, "recovery": 50,
            })
        self.assertEqual(numeric_rules.validate_character_level(
            120, progression, 120), 120)
        with self.assertRaises(ValueError):
            numeric_rules.validate_character_level(121, progression, 120)
        with self.assertRaises(ValueError):
            numeric_rules.character_max_level(progression, 0)

    def test_reinforcement_and_breakthrough_cost_formulas(self):
        progression = numeric_rules.load_character_progression()
        self.assertEqual(numeric_rules.character_reinforcement_cost(1, progression), {
            "required_level": 10, "material_count": 1, "money_cost": 100,
        })
        self.assertEqual(numeric_rules.character_reinforcement_cost(10, progression), {
            "required_level": 55, "material_count": 10, "money_cost": 1000,
        })
        self.assertEqual(numeric_rules.character_breakthrough_cost(4, progression, 120), {
            "required_level": 80, "material_count": 4, "money_cost": 4000,
            "new_max_level": 160,
        })

    def test_domain_loaders_reject_invalid_values(self):
        cases = (
            ("commander_progression.json", numeric_rules.load_commander_progression,
             lambda data: data["experience_formula"].update(base=0)),
            ("commander_progression.json", numeric_rules.load_commander_progression,
             lambda data: data.update(max_level=100)),
            ("character_progression.json", numeric_rules.load_character_progression,
             lambda data: data.update(base_max_level=0)),
            ("character_progression.json", numeric_rules.load_character_progression,
             lambda data: data["experience_formula"].update(base=0)),
            ("recovery.json", numeric_rules.load_recovery_rules,
             lambda data: data.update(stamina_seconds_per_point=3599)),
            ("recovery.json", numeric_rules.load_recovery_rules,
             lambda data: data.update(bp_cap=4)),
            ("economy_rewards.json", numeric_rules.load_economy_rewards,
             lambda data: data.update(initial_money=True)),
            ("economy_rewards.json", numeric_rules.load_economy_rewards,
             lambda data: data["restaurant"].update(fullness_gains=[0.1] * 4)),
            ("boss_combat.json", numeric_rules.load_boss_combat,
             lambda data: data["scoring"].update(boost_rate_max=0.5)),
        )
        for index, (filename, loader, mutate) in enumerate(cases):
            with open(numeric_rules.CONFIG_DIR / filename, encoding="utf-8") as source:
                invalid = json.load(source)
            mutate(invalid)
            with self.subTest(case=index):
                with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as file:
                    json.dump(invalid, file)
                    path = file.name
                try:
                    with self.assertRaises(ValueError):
                        loader(path)
                finally:
                    os.unlink(path)

    def test_duplicate_json_keys_are_rejected(self):
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as file:
            file.write('{"schema_version":1,"schema_version":1}')
            path = file.name
        try:
            with self.assertRaisesRegex(ValueError, "duplicate key"):
                numeric_rules.load_commander_progression(path)
        finally:
            os.unlink(path)

    def test_io_and_json_errors_propagate(self):
        with self.assertRaises(FileNotFoundError):
            numeric_rules.load_commander_progression(
                "not-a-real-balance-rules-file.json")
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as file:
            file.write("{")
            path = file.name
        try:
            with self.assertRaises(json.JSONDecodeError):
                numeric_rules.load_commander_progression(path)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
