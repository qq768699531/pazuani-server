import copy
import tempfile

from tools import skill_presets
from tests.mysql_instance import seed_db, test_db
from tools import skill_simulation
import unittest
from unittest.mock import Mock

from game import character_definitions
from game import character_inventory
from game import puzzle_rules
from game import definition_edits as admin
from . import fixtures


class PuzzleRulesTests(unittest.TestCase):
    def test_missing_combo_multiplier_cannot_zero_party_damage(self):
        unmeasured = dict(em_cnattypeid=32, em_cnat_ci=0, em_cnat_cf=0.0, em_cnatname="山に籠る者LV3")
        configured = dict(unmeasured, em_cnat_ci=8, em_cnat_cf=1.25)
        param = dict(em_cnat=unmeasured, em_cnat2=configured, awake_skill_1=1)
        self.assertEqual(puzzle_rules.active_skills(param, 0), [])
        base, awake = puzzle_rules.active_skills(param, 1)
        self.assertEqual(base["em_cnattypeid"], 10000)
        self.assertEqual(awake, configured)
        self.assertEqual(unmeasured["em_cnattypeid"], 32)
        param.update(em_cnat=configured, em_cnat2=unmeasured)
        self.assertEqual(puzzle_rules.active_skills(param, 1), [configured])

    def test_base_shapes_attributes_and_default_text(self):
        rules = puzzle_rules.special_rules()
        self.assertEqual(len({tuple(r["shape"]) for r in rules}), 20)
        self.assertEqual([i for r in rules for i in r["ids"]], list(range(1, 101)))
        self.assertEqual(rules[0]["shape"], ["####"])
        self.assertEqual(rules[19]["rate"], 6)
        self.assertEqual(rules[10]["symbol"], "GOKURAKUGEKI")
        self.assertEqual(rules[10]["name"], "極楽激")
        self.assertEqual(rules[14]["name"], "月煌斬")
        for geo, label in [(18, "空斬激"), (19, "海斬激"), (20, "天突")]:
            self.assertEqual(rules[geo - 1]["name"], label)
            param = dict(em_geo=geo, em_spatname=label, em_spatinst=puzzle_rules.special_text(geo)[1])
            self.assertEqual(puzzle_rules.display_special(param, 1)["em_spatinst"], puzzle_rules.special_text(geo, 1)[1])
            param["em_spatinst"] = "custom"
            self.assertEqual(puzzle_rules.display_special(param, 1)["em_spatinst"], "custom")
        self.assertEqual(len({r["name"] for r in rules}), 20)
        self.assertTrue(all(not r["name"].isascii() for r in rules))
        percentages = ("１００", "１００", "１５０", "１５０", "１５０", "２００", "２００", "２００", "２００", "２００",
                       "３００", "３００", "４００", "４００", "５００", "１５０", "１５０", "３００", "３００", "６００")
        for geo, rule in enumerate(rules, 1):
            expected = f"全体攻撃を行い\n威力が{percentages[geo - 1]}％になる"
            self.assertEqual(puzzle_rules.special_text(geo), (rule["name"], expected))
            for attr in range(5):
                old = dict(em_geo=geo, em_spatname="兜割",
                           em_spatinst="総大将・助っ人限定。同じ属性の陣形で敵全体を攻撃。基本倍率×1。")
                result = puzzle_rules.display_special(old, attr)
                self.assertEqual(result["em_spatname"], rule["name"])
                self.assertEqual(result["em_spatinst"], expected)
                old["em_spatname"] = "custom"
                self.assertEqual(puzzle_rules.display_special(old, attr), old)

    def test_generated_special_and_no_shape(self):
        old = dict(em_geo=13, em_spatname="【生成】神送り",
                   em_spatinst="総大将・助っ人限定。氷の陣形で敵全体を攻撃。\n基本倍率×4。")
        self.assertEqual(puzzle_rules.display_special(old, 1),
                         dict(old, em_spatinst="全体攻撃を行い\n威力が４００％になる"))
        empty = dict(em_geo=0, em_spatname="なし", em_spatinst="")
        self.assertEqual(puzzle_rules.display_special(dict(empty, em_spatinst="なし"), 0), empty)
        self.assertEqual(puzzle_rules.display_special(empty, 0), empty)

    def test_effects_reach_all_four_slots_and_existing_party_without_rewriting_stock(self):
        with tempfile.TemporaryDirectory() as folder:
            db = test_db(folder)
            before = character_definitions.load(db)
            stock = character_definitions.stock_character(before, 1, db=seed_db())
            original = copy.deepcopy(stock)
            missing = admin.skill_library(db)["missing_skills"]
            self.assertEqual(fixtures.add_skill_presets(db, missing), before)
            rows = admin.skill_library(db)["records"]
            # Several named abilities now share a type. Only newly added presets
            # and the two built-in block effects use the generic preset labels.
            records = [row for row in rows if row["kind"] == "skill"]
            disabled = [r for r in records if r["param"]["em_cnattypeid"] == 10000]
            self.assertIn("なし", {r["name"] for r in disabled})
            self.assertNotIn("神彩全照LV4", {r["name"] for r in disabled})
            for row in disabled:
                self.assertFalse(puzzle_rules.active_skills({"em_cnat": row["param"]}, 99))
            skills = {row["param"]["em_cnattypeid"]: row for row in records if row not in disabled}
            self.assertEqual(set(skills), set(range(1, 128)))
            for raw in {index + 1 for index in missing} | {56, 57}:
                row = skills[raw]
                self.assertEqual(row["name"], puzzle_rules.SKILL_NAMES[raw - 1])
                self.assertEqual(row["description"], puzzle_rules.description(raw - 1))
            red = next(row for row in records if row["name"] == "火の刀LV2")
            self.assertIn("増やす", skills[56]["description"])
            self.assertIn("減らす", skills[57]["description"])
            self.assertIn("千両箱", skills[10]["description"])
            fixtures.copy_skill(db, 99999, "skill", skills[127]["id"], skills[127]["revision"])
            updated, _ = admin.update_characters(db, [dict(
                id=1, skill_1=red["id"], skill_2=skills[21]["id"], skill_3=skills[34]["id"],
                skill_4=99999, special={"em_geo": 20})])
            self.assertEqual(updated[1], character_definitions.load(db)[1])
            party = character_inventory._project_character(stock, 1, 0, updated, 0, 0, 0, "test")
            param = party["param"]
            self.assertEqual([param[k]["em_cnattypeid"] for k in character_definitions.SKILLS], [1, 21, 34, 127])
            self.assertEqual(param["em_cnat"]["em_cnat_red"], 0.1)
            self.assertAlmostEqual(1 + param["em_cnat"]["em_cnat_red"], 1.1)
            self.assertEqual(param["em_spat"]["em_spatname"], "天突")
            self.assertEqual(param["em_spat"]["em_spatinst"], "全体攻撃を行い\n威力が６００％になる")
            self.assertEqual(stock, original)

    def test_every_type_and_stage_reaches_battle_without_losing_parameters(self):
        for index in range(127):
            skill = skill_presets.skill_preset(index)
            param = dict(em_cnat=skill, awake_skill_1=2, awake_skill_2=5, awake_skill_3=7)
            for slot in range(2, 5):
                param[f"em_cnat{slot}"] = dict(skill, em_cnat_ci=slot + 100)
            for level, slot in ((0, 0), (1, 0), (2, 2), (4, 2), (5, 3), (6, 3), (7, 4), (99, 4)):
                unit = dict(param={}, awake_param={"lv": level})
                puzzle_rules.project_skills(unit, param)
                expected = [skill] + ([param[f"em_cnat{slot}"]] if slot else [])
                self.assertEqual(unit["skill"], expected)
                self.assertIsNot(unit["skill"][0], unit["param"]["em_cnat"])
        for index in (73, 74, 106, 107):
            values = skill_presets.skill_preset(index)
            key = "em_cnat_countup" if index < 100 else "em_cnat_dropbox"
            self.assertGreater(values[key], values["em_cnat_ci"])

    def test_inactive_slots_do_not_shift_awakened_skill_or_stack_lower_stages(self):
        empty = dict(em_cnattypeid=10000)
        skill = skill_presets.skill_preset(20)
        param = dict(em_cnat=empty, em_cnat2=skill, em_cnat3=empty, awake_skill_1=1, awake_skill_2=2)
        self.assertEqual(puzzle_rules.active_skills(param, 0), [])
        self.assertEqual(puzzle_rules.active_skills(param, 1), [empty, skill])
        self.assertEqual(puzzle_rules.active_skills(param, 2), [])
        self.assertEqual(puzzle_rules.active_skills(dict(param, awake_skill_1=0), 1), [])

    def test_simulation_covers_every_type_at_each_grade_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as folder:
            from tests.mysql_instance import test_db
            target = test_db(folder)
            before = character_definitions.load(target)
            catalog = skill_simulation.generate(target)
            self.assertEqual(character_definitions.load(target), before)
            self.assertEqual(len(before), len(catalog))
            for slot in character_definitions.SKILLS:
                self.assertEqual({row["param"][slot]["em_cnattypeid"] for row in catalog.values()},
                                 set(range(1, 128)))
            first = catalog[min(catalog)]["param"]
            self.assertTrue(all(first[key] == 0 for key in puzzle_rules.AWAKE_THRESHOLDS))
            first.update(awake_skill_1=1, awake_skill_2=5, awake_skill_3=10)
            for level, slot in ((0, None), (1, "em_cnat2"), (5, "em_cnat3"), (10, "em_cnat4")):
                expected = [first["em_cnat"]] + ([first[slot]] if slot else [])
                self.assertEqual(puzzle_rules.active_skills(first, level), expected)
            self.assertEqual([skill_simulation.simulate(20, i)["em_cnat_cf"] for i in range(4)],
                             [1.1, 1.15, 1.2, 1.3])

    def test_grace_drop_boost_uses_the_best_active_rate_once(self):
        tx = Mock()
        tx.party_grace_effects.return_value = []
        tx.party_members.return_value = [(1, 0), (2, 0), (3, 0)]
        catalog = {i: {"param": {"em_cnat": {"em_cnattypeid": 101, "em_cnat_cf": factor}}}
                   for i, factor in enumerate((1.05, 1.15, 1.10), 1)}
        self.assertEqual(puzzle_rules.reward_rates(tx, "player", catalog), {"grace": 11500})

    def test_reward_limits_and_strongest_only(self):
        tx = Mock()
        tx.party_grace_effects.return_value = []
        tx.party_members.return_value = [(member, 0) for member in range(5)]
        def member(raw, **fields):
            return {"param": {"em_cnat": dict(em_cnattypeid=raw, **fields)}}
        catalog = {0: member(10, em_cnat_dropbox=1.2), 1: member(43, em_cnat_cf=1.5),
                   2: member(21, em_cnat_cf=1.1), 3: member(13, em_cnat_bossget=5),
                   4: member(21, em_cnat_cf=100)}
        rates = puzzle_rules.reward_rates(tx, "player", catalog)
        self.assertEqual(puzzle_rules.boss_chance(rates, 0.3), 1)
        self.assertEqual(puzzle_rules.rewards({"skill_rates": rates}, 51, 10), (76, 11))
        self.assertEqual(puzzle_rules.rewards({}, 51, 10), (51, 10))
