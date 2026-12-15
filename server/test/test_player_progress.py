import unittest

from player_progress import MAX_INT, PlayerProgress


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


if __name__ == "__main__":
    unittest.main()
