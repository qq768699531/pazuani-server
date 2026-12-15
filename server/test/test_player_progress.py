import unittest

from player_progress import MAX_INT, ExperienceCurve, ExperiencePosition, PlayerProgress


class PlayerProgressTests(unittest.TestCase):
    def test_home_projection_keeps_limits_distinct(self):
        progress = PlayerProgress(3, 25, 10, 40, 4, 17, 8)
        self.assertEqual(progress.home_fields(), {
            "user_status": {"lv": 3, "exp": 25},
            "lv_status": {"pl_beforexp": 10, "pl_nextexp": 40,
                          "pl_maxconsumption": 4, "pl_maxcost": 17,
                          "pl_maxfriend": 8},
        })

    def test_rejects_invalid_values_without_inventing_level_rules(self):
        for invalid in (True, -1, MAX_INT + 1, 1.0, None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                PlayerProgress(1, invalid, 0, 0, 0, 0, 0)
        progress = PlayerProgress(0, MAX_INT, 20, 10, 0, 0, 0)
        self.assertEqual(progress.home_fields()["user_status"]["exp"], MAX_INT)


class ExperienceCurveTests(unittest.TestCase):
    def test_formula_thresholds_and_boundaries(self):
        curve = ExperienceCurve(base=10, linear=2, quadratic=1)
        self.assertEqual([curve.threshold(level) for level in range(1, 5)],
                         [0, 10, 23, 41])
        self.assertEqual(curve.gain(9, 0), ExperiencePosition(1, 9, 0, 10))
        self.assertEqual(curve.gain(9, 1), ExperiencePosition(2, 10, 10, 23))
        self.assertEqual(curve.gain(9, 32), ExperiencePosition(4, 41, 41, 66))

    def test_crosses_level_100_and_many_levels(self):
        curve = ExperienceCurve(base=10, linear=2, quadratic=1)
        self.assertEqual(curve.threshold(102), 349460)
        self.assertEqual(curve.gain(20, 349440),
                         ExperiencePosition(102, 349460, 349460, 359873))

    def test_fast_large_gain_and_representable_limit(self):
        curve = ExperienceCurve(base=1, linear=0, quadratic=0)
        self.assertEqual(curve.gain(0, MAX_INT - 1),
                         ExperiencePosition(MAX_INT, MAX_INT - 1, MAX_INT - 1, MAX_INT))
        with self.assertRaises(OverflowError):
            curve.gain(0, MAX_INT)
        with self.assertRaises(OverflowError):
            curve.gain(MAX_INT, 1)

    def test_invalid_inputs_are_rejected(self):
        for coefficients in ((0, 0, 0), (True, 0, 0), (1, -1, 0),
                             (1, 0, MAX_INT + 1), (1, 0, 1.0)):
            with self.subTest(coefficients=coefficients), self.assertRaises(ValueError):
                ExperienceCurve(*coefficients)
        curve = ExperienceCurve(1, 1, 1)
        for args in ((True, 1), (1, -1), (1, 1.0), (MAX_INT + 1, 0)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                curve.gain(*args)
        for level in (0, True, MAX_INT + 2):
            with self.subTest(level=level), self.assertRaises(ValueError):
                curve.threshold(level)

    def test_summed_thresholds_match_formula(self):
        for coefficients in ((1, 0, 0), (4, 3, 0), (7, 0, 2), (3, 2, 5)):
            curve = ExperienceCurve(*coefficients)
            total = 0
            for level in range(1, 150):
                self.assertEqual(curve.threshold(level), total)
                total += (coefficients[0] + coefficients[1] * (level - 1)
                          + coefficients[2] * (level - 1) ** 2)


if __name__ == "__main__":
    unittest.main()
