import unittest

from tools.mysql_definitions import seed_data


class ClientEffectTests(unittest.TestCase):
    def test_video_counter_needs_percent_and_damage(self):
        data = seed_data()
        row = next(r for r in data["skill_effects"]["rows"] if r[0] == 2289)
        self.assertEqual(row[1], 38)
        self.assertTrue(50 <= row[4] <= 100)
        self.assertGreater(row[-1], 0)

    def test_generated_slots_are_identifiable_and_do_not_suppress_own_color(self):
        data = seed_data()
        names = {k: (name, text) for k, name, text, _ in data["skills"]["rows"]}
        effects = {r[0]: r[1:] for r in data["skill_effects"]["rows"]}
        specials = {r[0]: r[1] for r in data["specials"]["rows"]}
        for key, special, normal, *awake in data["character_skills"]["rows"]:
            if key == 483:
                self.assertIn("生成", names[normal][1])
                self.assertIn("生成", specials[special])
                self.assertEqual(names[normal][0], "嵐の召喚LV1")
                self.assertGreater(effects[normal][6], 0)
            for skill in [normal, *awake]:
                if names[skill][1].startswith("【生成】"):
                    self.assertNotEqual(effects[skill][0], 15)

    def test_skill_descriptions_have_one_source_label(self):
        data = seed_data()
        from tools.character_data.skill_effect_fit import initialize
        # No.4603 的资料把旧标识放在开头，初始模板放在结尾。
        skill = next(r for r in data["skills"]["rows"] if r[1] == "登用の達人LV6")
        skill[2] = "（推定）だるまのドロップ率を上げる。"
        effect = next(r for r in data["skill_effects"]["rows"] if r[0] == skill[3])
        effect[1:] = [8] + [0] * (len(effect) - 2)
        data["character_skills"]["rows"][0][2] = skill[0]
        initialize(data)
        self.assertEqual(skill[2], "【パラメータ推定】だるまのドロップ率を上げる。")
        for key, _, text, _ in data["skills"]["rows"]:
            self.assertLessEqual(text.count("推定") + text.count("【生成】"), 1, key)

    def test_client_units_and_thresholds(self):
        from tools.character_data.skill_effect_fit import estimate
        combo = estimate(32, "連激の達人・十二LV2", "")
        self.assertEqual(combo["ci"], 12)
        self.assertGreater(combo["cf"], 1)
        dance = estimate(75, "玉虫色の演舞LV2", "")
        self.assertEqual((dance["ci"], dance["countup"]), (3, 6))
        self.assertGreater(dance["bossget"], dance["cf"])
        self.assertGreater(estimate(14, "みかわしの衣LV3", "")["leaderdf"], 0)
        self.assertLess(estimate(14, "みかわしの衣LV3", "")["leaderdf"], 1)
        self.assertEqual(estimate(76, "神気攻化・氷LV2", "")["blue"], 1)
        self.assertGreater(estimate(76, "神気攻化・氷LV2", "")["leaderat"], 1)

    def test_reimport_preserves_manual_rates_and_disabled_stage(self):
        from tools.character_data.skill_effect_fit import initialize
        data = seed_data()
        row = next(r for r in data["skill_effects"]["rows"] if r[0] == 2289)
        row[4] = 37
        rules = data["awakening_rules"]["rows"]
        stage = next(r for r in rules if r[:3] == ["model", 9140, 1])
        stage[-1] = 0
        size = len(rules)
        initialize(data)
        self.assertEqual(row[4], 37)
        self.assertEqual(len(rules), size)
        self.assertEqual(stage[-1], 0)
