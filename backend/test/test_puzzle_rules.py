import tempfile
import unittest
from unittest.mock import Mock

import character_definitions
import character_inventory
import puzzle_rules
from database import admin_definitions as admin
from . import fixtures


class PuzzleRulesTests(unittest.TestCase):
    def test_base_shapes_attributes_and_legacy_text(self):
        rules = puzzle_rules.special_rules()
        self.assertEqual(len({tuple(r["shape"]) for r in rules}), 20)
        self.assertEqual([i for r in rules for i in r["ids"]], list(range(1, 101)))
        self.assertEqual(rules[0]["shape"], ["####"])
        self.assertEqual(rules[19]["rate"], 6)
        for geo, rule in enumerate(rules, 1):
            for attr, color in enumerate(puzzle_rules.ATTRIBUTES):
                old = dict(em_geo=geo, em_spatname="ローカル必殺 02", em_spatinst="Local special type 02.")
                result = puzzle_rules.display_special(old, attr)
                self.assertEqual(result["em_spatname"], rule["name"] + "・" + color)
                self.assertIn(str(sum(row.count("#") for row in rule["shape"])) + "個", result["em_spatinst"])
                old["em_spatname"] = "custom"
                self.assertEqual(puzzle_rules.display_special(old, attr), old)

    def test_effects_reach_all_four_slots_and_existing_party_without_rewriting_stock(self):
        with tempfile.TemporaryDirectory() as folder:
            db = fixtures.two_databases(folder)
            before = character_definitions.load(db)
            stock = character_definitions.stock_character(before, 1)
            missing = admin.skill_library(db)["missing_skills"]
            self.assertEqual(admin.add_skill_presets(db, missing), before)
            rows = admin.skill_library(db)["records"]
            skills = {row["param"]["em_cnattypeid"]: row for row in rows if row["kind"] == "skill"}
            admin.copy_skill(db, 99999, "skill", skills[127]["id"], skills[127]["revision"])
            updated, _ = admin.update_characters(db, [dict(
                id=1, skill_1=skills[1]["id"], skill_2=skills[21]["id"], skill_3=skills[34]["id"],
                skill_4=99999, special={"em_geo": 20})])
            self.assertEqual(updated[1], character_definitions.load(db)[1])
            party = character_inventory._project_character(stock, 1, 0, updated, 0, 0, 0, "test")
            param = party["param"]
            self.assertEqual([param[k]["em_cnattypeid"] for k in character_definitions.SKILLS], [1, 21, 34, 127])
            self.assertEqual(param["em_cnat"]["em_cnat_red"], 1.1)
            self.assertIn("TENTOTU", param["em_spat"]["em_spatname"])
            self.assertEqual(stock["param"], before[1]["param"])

    def test_reward_limits_and_strongest_only(self):
        tx = Mock()
        tx.party_members.return_value = range(5)
        def member(raw, **fields):
            return {"param": {"em_cnat": dict(em_cnattypeid=raw, **fields)}}
        catalog = {0: member(10, em_cnat_dropbox=1.2), 1: member(43, em_cnat_cf=1.5),
                   2: member(21, em_cnat_cf=1.1), 3: member(13, em_cnat_bossget=5),
                   4: member(21, em_cnat_cf=100)}
        rates = puzzle_rules.reward_rates(tx, "player", catalog)
        self.assertEqual(puzzle_rules.boss_chance(rates, 0.3), 1)
        self.assertEqual(puzzle_rules.rewards({"skill_rates": rates}, 51, 10), (76, 11))
        self.assertEqual(puzzle_rules.rewards({}, 51, 10), (51, 10))
