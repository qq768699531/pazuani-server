"""Skill evidence by artwork, not collection number, on the v63000 catalog."""
import unittest

from game import character_definitions, puzzle_rules
from tests.mysql_instance import seed_db


class RestoredSkills(unittest.TestCase):
    def test_happi_and_hunt_targets(self):
        from game import event_boards
        from unittest.mock import patch
        p = self.by_model[9901]
        def bonus(level):
            return event_boards._cloak(dict(param=p, awake_param=dict(lv=level),
                                            skill=puzzle_rules.active_skills(p, level)))
        self.assertFalse(bonus(9))
        with patch("game.event_boards.secrets.randbelow", side_effect=lambda n: n - 1):
            self.assertEqual(event_boards.throw([bonus(10), 3])[-2:], [3, 2])
        rates = {}
        for model in (9626, 9869):
            skill = self.by_model[model]["em_cnat"]
            puzzle_rules._hunt_bonus(rates, skill["em_cnattypeid"] - 1, skill)
        self.assertEqual(rates, {"convert1384_790": 20, "attract1750": 40})

    def test_event_cards_in_catalog_and_inventory(self):
        db = seed_db()
        catalog = character_definitions.load(db)
        for model, stats, geo, normal, awake in (
            (9810, (24, 3114, 2365, 704), 12, "エンカウントダウンLV3", "嵐の休息LV2"),
            (9811, (25, 2617, 2922, 356), 19, "ガーディアンキラーLV3", "氷の召喚LV3"),
            (9812, (25, 2725, 2863, 360), 18, "アンロック・ブロンズLV3", "指南の仙人LV3"),
            (9813, (25, 2622, 2924, 358), 11, "ブースト・神符LV3", "刃気刀化・聖LV2"),
            (9814, (26, 3045, 2232, 2006), 11, "ウォークプラスLV1", "神彩回天LV2"),
            (9650, (30, 3711, 3720, 2350), 14, "金運上昇LV6", "金運上昇LV4"),
            (9767, (32, 3265, 3331, 3683), 13, "我武者羅の陣LV4", "神彩全照LV3"),
        ):
            with self.subTest(model=model):
                key = next(k for k, u in catalog.items() if u["model_id"] == model)
                stock = character_definitions.stock_character(catalog, key, 1, db=db)
                for p in (catalog[key]["param"], stock["param"]):
                    self.assertEqual(tuple(p[k] for k in ("cost", "em_hpmax", "em_atmax", "em_remax")), stats)
                    self.assertEqual(p["em_spat"]["em_geo"], geo)
                    self.assertEqual(p["em_cnat"]["em_cnatname"], normal)
                    self.assertEqual(p["em_cnat2"]["em_cnatname"], awake)
        p = self.by_model[9650]
        self.assertEqual(len(puzzle_rules.active_skills(p, 9)), 1)
        self.assertEqual(puzzle_rules.active_skills(p, 10)[1]["em_cnatname"], "金運上昇LV4")
        self.assertEqual(len(puzzle_rules.active_skills(self.by_model[5391], 99)), 2)
        self.assertEqual(self.by_model[9120]["awake_skill_1"], 10)
        self.assertEqual(self.by_model[9814]["em_cnat"]["em_cnat_ci"], 1)

    def test_team_color_and_leader_effects(self):
        active = puzzle_rules.active_skills
        full = active(self.by_model[9767], 0)[1]
        self.assertEqual(full["em_cnattypeid"], 126)
        self.assertEqual([full["em_cnat_" + field] for field in ("cf", "leaderat", "friendat")], [1, 1, 1])
        fields = ("leaderdf", "dropdaruma", "dropitem", "dropbox", "bossget")
        self.assertEqual([full["em_cnat_" + f] for f in fields], [1.03, 1.06, 1.09, 1.12, 1.15])
        self.assertEqual(len(active(self.by_model[9814], 9)), 1)
        heal = active(self.by_model[9814], 10)[1]
        self.assertEqual([heal["em_cnat_" + f] for f in ("cf", "leaderat", "friendat", "bossget")],
                         [1, 0, 1, 1.1])
        blade = active(self.by_model[8748], 10)[1]
        self.assertEqual((blade["em_cnattypeid"], blade["em_cnat_leaderat"]), (120, 1.15))
        self.assertEqual([blade["em_cnat_" + f] for f in ("red", "blue", "green", "yellow", "purple")],
                         [1, 0, 1, 1, 0])

    def test_initial_awakening_is_distinct_from_missing_and_upgrades_once(self):
        for model, levels in ((9013, (0, 15, 40)), (8375, (0, 15, 40)), (9767, (0, 1000, 1000)),
                              (9650, (10, 1000, 1000))):
            p = self.by_model[model]
            self.assertEqual(tuple(p[k] for k in puzzle_rules.AWAKE_THRESHOLDS), levels)
            for lv in (0, 9, 10, 14, 15, 39, 40, 99):
                skills = puzzle_rules.active_skills(p, lv)
                self.assertEqual(len(skills), 1 + int(lv >= levels[0]))
                if len(skills) == 2:
                    self.assertEqual(skills[1], p["em_cnat" + str(1 + sum(n <= lv for n in levels))])
        p = self.by_model[9767].copy()
        puzzle_rules.project_awakening(p, {})
        self.assertEqual(len(puzzle_rules.active_skills(p, 99)), 1)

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
