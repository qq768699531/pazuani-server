import tempfile
import unittest

from tests import definition_fixtures
from tests.mysql_instance import seed_db, test_db
from game import numeric_rules as loaders
from game.domain import numeric_rules
from database import definitions


class NumericRulesTests(unittest.TestCase):
    def test_domain_files_contain_data_only_and_load_separately(self):
        commander = loaders.load_commander_progression(seed_db())
        self.assertEqual((commander["initial_level"], commander["initial_total_experience"]),
                         (1, 0))
        self.assertEqual(commander["experience_formula"], {
            "base": 100, "linear": 20, "quadratic": 1, "late_quadratic": 7, "taper": 2,
        })
        self.assertNotIn("max_level", commander)
        self.assertNotIn("level_cap", commander)
        character = loaders.load_character_progression(seed_db())
        self.assertNotIn("base_max_level", character)
        self.assertEqual(character["experience_tables"]["0"]["1"], 101)
        self.assertEqual(character["experience_tables"]["1"]["1"], 201)
        self.assertNotIn("initial_attributes", character)
        recovery = loaders.load_recovery_rules(seed_db())
        self.assertEqual(recovery["stamina_cap_formula"], {
            "base": 15, "levels_per_step": 2, "points_per_step": 1,
        })
        for level, expected in ((1, 15), (2, 15), (5, 17), (7, 18), (9, 19), (10, 19),
                                (102, 65), (149, 88), (156, 92), (227, 121), (235, 123),
                                (236, 123), (325, 145), (923, 295)):
            self.assertEqual(numeric_rules.stamina_cap_for_commander_level(level, recovery), expected, level)
        self.assertEqual(recovery["bp_cap"], 3)
        economy = loaders.load_economy_rewards(seed_db())
        self.assertEqual((economy["initial_money"], economy["initial_anitama"]), (1000, 100))
        home = loaders.load_home_menu(seed_db())

        self.assertEqual(home["initial_display_name"], "Player")
        for domain in (commander, character, recovery, economy, home["initial_settings"]):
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
        rules = loaders.load_commander_progression(seed_db())
        with self.assertRaises(TypeError):
            rules["initial_level"] = 2
        with self.assertRaises(TypeError):
            rules["experience_formula"]["base"] = 1

    def test_home_settings_reject_unsafe_background_and_flag_values(self):
        settings = loaders.load_home_menu(seed_db())["initial_settings"]
        for key, value in (("bgno", 10), ("bgno", -1), ("neko", True),
                           ("fpno", 2), ("reduced_flag", 2), ("msn", -1)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                numeric_rules.validate_home_settings({**settings, key: value})
        with self.assertRaises(TypeError):
            settings["bgno"] = 1

    def test_initial_display_name_is_validated_when_loading_home_rules(self):
        data = {"initial_display_name": "Player",
                "initial_settings": dict(loaders.load_home_menu(seed_db())["initial_settings"])}
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            for name in ("", " ", "bad\nname", "a" * 257, None):
                with self.subTest(name=name):
                    definition_fixtures.save_rules(path, "home_menu_rules", {**data, "initial_display_name": name})
                    self.assertRaises(ValueError, loaders.load_home_menu, path)

    def test_commander_progression_is_uncapped_and_uses_its_own_formula(self):
        rules = loaders.load_commander_progression(seed_db())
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
        previous = numeric_rules.commander_cumulative_experience_for_level(103, formula)
        self.assertEqual(after - previous, 82537)

    def test_original_commander_remaining_xp_fits_single_level(self):
        formula = loaders.load_commander_progression(seed_db())["experience_formula"]
        # docs/VIDEO_923.md 原图显示的是剩余经验，不能将其直接设为整级经验。
        for level, remaining in ((2, 13), (5, 211), (7, 294), (12, 864), (62, 13343),
                                 (82, 31649), (102, 56966), (149, 96283), (160, 197535),
                                 (227, 290545), (235, 272332), (325, 85609), (752, 45037),
                                 (904, 1274485), (920, 1653696)):
            with self.subTest(level=level):
                end = numeric_rules.commander_cumulative_experience_for_level(level + 1, formula)
                self.assertEqual(numeric_rules.commander_level_for_total_experience(end - remaining, formula),
                                 level)
                self.assertEqual(numeric_rules.commander_level_for_total_experience(end - 1, formula), level)
                self.assertEqual(numeric_rules.commander_level_for_total_experience(end, formula), level + 1)
                if level in (904, 920):
                    start = numeric_rules.commander_cumulative_experience_for_level(level, formula)
                    fill = (end - remaining - (start - 1)) / (end - start)
                    self.assertAlmostEqual(fill, {904: 0.765, 920: 0.70}[level], delta=0.015)

    def test_experience_boundaries_and_overflow_are_explicit(self):
        rules = loaders.load_commander_progression(seed_db())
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
        flat_cost = {"base": 7, "linear": 0, "quadratic": 0, "late_quadratic": 0, "taper": 0}
        with self.assertRaises(OverflowError):
            numeric_rules.commander_cumulative_experience_for_level(high_level, flat_cost)
        self.assertNotIn("level_cap", loaders.load_commander_progression(seed_db()))

    def test_character_progression_respects_level_and_breakthrough_caps(self):
        progression = loaders.load_character_progression(seed_db())
        self.assertEqual(numeric_rules.character_max_level(progression, 120), 120)
        self.assertEqual(numeric_rules.character_max_level(progression, 120, 4), 160)
        self.assertEqual(numeric_rules.character_cumulative_experience_for_level(
            2, progression, 120), 101)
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
            numeric_rules.character_cumulative_experience_for_level(121, progression, 120)
        tier_four_cap_xp = numeric_rules.character_cumulative_experience_for_level(
            160, progression, 120, breakthrough_tier=4)
        self.assertEqual(numeric_rules.character_level_for_total_experience(
            tier_four_cap_xp, progression, 120, breakthrough_tier=4), 160)
        self.assertEqual(numeric_rules.validate_character_level(
            120, progression, 120), 120)
        with self.assertRaises(ValueError):
            numeric_rules.validate_character_level(121, progression, 120)
        with self.assertRaises(ValueError):
            numeric_rules.character_max_level(progression, 0)

    def test_domain_loaders_reject_invalid_values(self):
        cases = (
            ("commander_progression_rules", loaders.load_commander_progression,
             lambda data: data["experience_formula"].update(base=0)),
            ("commander_progression_rules", loaders.load_commander_progression,
             lambda data: data.update(max_level=100)),
            ("commander_progression_rules", loaders.load_commander_progression,
             lambda data: data["max_team_cost"].update(interval=0)),
            ("character_progression_rules", loaders.load_character_progression,
             lambda data: data["breakthrough"].update(max_tier=0)),
            ("character_progression_rules", loaders.load_character_progression,
             lambda data: data["experience_tables"]["0"].update({"1": 0})),
            ("recovery_rules", loaders.load_recovery_rules,
             lambda data: data.update(stamina_seconds_per_point=3599)),
            ("recovery_rules", loaders.load_recovery_rules,
             lambda data: data.update(bp_cap=4)),
            ("recovery_rules", loaders.load_recovery_rules,
             lambda data: data["stamina_cap_formula"].update(levels_per_step=0)),
            ("recovery_rules", loaders.load_recovery_rules,
             lambda data: data["stamina_cap_formula"].update(points_per_step=-1)),
            ("economy_rules", loaders.load_economy_rewards,
             lambda data: data.update(initial_money=True)),
            ("economy_rules", loaders.load_economy_rewards,
             lambda data: data["restaurant"].update(fullness_gains=[0.1] * 4)),
        )
        with tempfile.TemporaryDirectory() as directory:
            path = test_db(directory)
            for index, (domain, loader, mutate) in enumerate(cases):
                invalid = definitions.read_rules(seed_db(), domain)
                mutate(invalid)
                with self.subTest(case=index):
                    definition_fixtures.save_rules(path, domain, invalid)
                    self.assertRaises(ValueError, loader, path)

    def test_invalid_rule_data_is_rejected(self):
        from database.core import connect
        with tempfile.TemporaryDirectory() as directory:
            db = test_db(directory)
            with connect(db) as conn, conn:
                conn.execute("DELETE FROM commander_progression_rules")
            with self.assertRaises(ValueError):
                loaders.load_commander_progression(db)


if __name__ == "__main__":
    unittest.main()
