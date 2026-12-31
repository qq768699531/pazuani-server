import unittest
from unittest.mock import Mock, patch

from game import battle_drops, normal_battles, puzzle_rules


class HuntSkills(unittest.TestCase):
    def test_hunt_weight_without_adding_unavailable_opponents(self):
        tx = Mock()
        tx.snapshot.return_value = {"hunt": [42, 69, 85, 97, 99]}
        tx.party_members.return_value = []
        tx.party_grace_effects.return_value = []
        skills = [dict(em_cnattypeid=41, em_cnatname="ねこ除け水桶LV5")]
        rates = puzzle_rules.reward_rates(tx, "7", {}, ally_skills=skills)
        waves = normal_battles._hunt_waves(tx, "7", 63301, rates)
        self.assertEqual(waves[1]["chara_id"], 788)
        self.assertNotIn(790, [w["chara_id"] for w in waves])

    def test_drop_conversion_frozen_before_debit(self):
        tx = Mock()
        tx.party_members.return_value = []
        tx.party_grace_effects.return_value = []
        tx.snapshot.return_value = None
        catalog = {788: {"star_level": 4}, 789: {"star_level": 5}}
        skills = [dict(em_cnattypeid=118, em_cnatname="銅たぬき磨き銀布LV2")]
        rates = puzzle_rules.reward_rates(tx, "7", {}, ally_skills=skills)
        row = dict(area_id=63302, drops=[dict(wave=1, slot=0, char_id=788, chance=50)])
        def roll():
            seq = {"battle_sequence": [{"drop_array": []}]}
            battle_drops.prepare(tx, "7", row, seq, catalog, rates=rates)
            return seq["battle_sequence"][0]["drop_array"]
        with patch("game.battle_drops.secrets.randbelow", side_effect=[0, 0]), \
                patch("game.battle_drops.gifts.available", return_value=True):
            self.assertEqual(roll(), [dict(type=3, slot=0, val1=789, val2=1)])
            tx.snapshot.return_value = tx.store.call_args.args[-1]
            self.assertEqual(roll()[0]["val1"], 789)
