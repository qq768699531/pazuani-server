import unittest

from game.player_progress import CommanderExperienceCurve, CommanderExperiencePosition
from tests.home_fixtures import CommanderProgress


class CommanderProgressTests(unittest.TestCase):
    def test_home_projection_keeps_limits_distinct(self):
        progress = CommanderProgress(3, 25, 10, 40, 4, 17, 8)
        self.assertEqual(progress.home_fields(), {
            "user_status": {"lv": 3, "exp": 25},
            "lv_status": {"pl_beforexp": 10, "pl_nextexp": 40,
                          "pl_maxconsumption": 4, "pl_maxcost": 17,
                          "pl_maxfriend": 8},
        })

    def test_rejects_invalid_values_without_inventing_level_rules(self):
        for invalid in (True, -1, 1.0, None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                CommanderProgress(1, invalid, 0, 0, 0, 0, 0)
        progress = CommanderProgress(10 ** 30, 10 ** 60, 20, 10, 0, 0, 0)
        self.assertEqual(progress.home_fields()["user_status"]["lv"], 10 ** 30)
        self.assertEqual(progress.home_fields()["user_status"]["exp"], 10 ** 60)


class CommanderExperienceCurveTests(unittest.TestCase):
    def test_formula_thresholds_and_boundaries(self):
        curve = CommanderExperienceCurve(base=10, linear=2, quadratic=1)
        self.assertEqual([curve.threshold(level) for level in range(1, 5)],
                         [0, 10, 23, 41])
        self.assertEqual(curve.gain(9, 0), CommanderExperiencePosition(1, 9, 0, 10))
        self.assertEqual(curve.gain(9, 1), CommanderExperiencePosition(2, 10, 10, 23))
        self.assertEqual(curve.gain(9, 32), CommanderExperiencePosition(4, 41, 41, 66))

    def test_crosses_level_100_and_many_levels(self):
        curve = CommanderExperienceCurve(base=10, linear=2, quadratic=1)
        self.assertEqual(curve.threshold(102), 349460)
        self.assertEqual(curve.gain(20, 349440),
                         CommanderExperiencePosition(102, 349460, 349460, 359873))

    def test_fast_large_gain_has_no_level_cap(self):
        curve = CommanderExperienceCurve(base=1, linear=0, quadratic=0)
        total = 10 ** 80
        self.assertEqual(curve.gain(total - 10, 10),
                         CommanderExperiencePosition(total + 1, total, total, total + 1))
        large_level = 10 ** 30
        quadratic = CommanderExperienceCurve(10, 2, 1)
        threshold = quadratic.threshold(large_level)
        result = quadratic.gain(0, threshold)
        self.assertEqual((result.level, result.before_experience), (large_level, threshold))
        self.assertGreater(result.next_experience, threshold)

    def test_invalid_inputs_are_rejected(self):
        for coefficients in ((0, 0, 0), (True, 0, 0), (1, -1, 0), (1, 0, 1.0)):
            with self.subTest(coefficients=coefficients), self.assertRaises(ValueError):
                CommanderExperienceCurve(*coefficients)
        curve = CommanderExperienceCurve(1, 1, 1)
        for args in ((True, 1), (1, -1), (1, 1.0)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                curve.gain(*args)
        for level in (0, True, -1):
            with self.subTest(level=level), self.assertRaises(ValueError):
                curve.threshold(level)

    def test_summed_thresholds_match_formula(self):
        for coefficients in ((1, 0, 0), (4, 3, 0), (7, 0, 2), (3, 2, 5)):
            curve = CommanderExperienceCurve(*coefficients)
            total = 0
            for level in range(1, 150):
                self.assertEqual(curve.threshold(level), total)
                total += (coefficients[0] + coefficients[1] * (level - 1)
                          + coefficients[2] * (level - 1) ** 2)


if __name__ == "__main__":
    unittest.main()
