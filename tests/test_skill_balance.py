"""Skill evidence by artwork, not collection number, on the v63000 catalog."""
import unittest

from game import character_definitions, puzzle_rules
from tests.mysql_instance import seed_db


class RestoredSkills(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.by_model = {u["model_id"]: u["param"] for u in character_definitions.load(seed_db()).values()}

    def test_grace_guide_uses_the_portrait_and_thresholds(self):
        # https://forum.gamer.com.tw/Co.php?bsn=23829&sn=417
        p = self.by_model[9353]
        self.assertEqual(p["em_cnat"]["em_cnatname"].replace(" ", ""), "加護集めの達人LV2")
        self.assertEqual([p[k] for k in puzzle_rules.AWAKE_THRESHOLDS], [15, 35, 99])
        self.assertEqual(len(puzzle_rules.active_skills(p, 14)), 1)
        self.assertEqual(puzzle_rules.active_skills(p, 35)[1]["em_cnattypeid"], 101)
        self.assertGreater(p["em_cnat"]["em_cnat_cf"], 1)

    def test_different_numbered_form_is_not_the_guide_target(self):
        self.assertNotIn("加護集め", self.by_model[9294]["em_cnat"]["em_cnatname"])
        for model in (482, 598, 9501, 9511, 100138):
            p = self.by_model[model]
            self.assertIn(p["em_spat"]["em_geo"], range(1, 21))
            self.assertTrue(puzzle_rules.active_skills(p, 0))
        self.assertEqual(self.by_model[9501]["em_spat"], self.by_model[9511]["em_spat"])

    def test_cloak_uses_current_artwork_even_where_old_book_points_to_another_skill(self):
        from game import event_boards
        for model in (9171, 9491):
            p = self.by_model[model]
            for lv, expected in ((9, 0), (10, 3), (30, 4), (99, 5)):
                active = puzzle_rules.active_skills(p, lv)
                self.assertEqual(event_boards._cloak(dict(param=p, awake_param=dict(lv=lv), skill=active)), expected)
                if expected:
                    self.assertEqual(active[1]["em_cnatname"], f"疾風の羽織LV{expected}")

    def test_preserve_no_ability_and_observed_video(self):
        self.assertFalse(puzzle_rules.active_skills(self.by_model[5181], 99))
        self.assertEqual(self.by_model[5181]["em_spat"]["em_geo"], 0)
        self.assertEqual(self.by_model[9140]["em_spat"]["em_geo"], 13)
        self.assertEqual(self.by_model[9140]["em_cnat"]["em_cnatname"], "反撃の名人LV5")
