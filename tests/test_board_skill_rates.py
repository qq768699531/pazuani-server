import unittest
from unittest.mock import patch

from game import puzzle_rules, quest_campaign, event_battles
from tests.test_board_events import BoardEventCase


class RateTests(unittest.TestCase):
    def test_same_family_does_not_stack(self):
        rates = {}
        for label in ('赤のマタタビ粉LV3', '赤のマタタビ粉LV1', 'ちびねこ除け瓶LV2'):
            puzzle_rules._hunt_bonus(rates, 40, dict(em_cnatname=label))
        self.assertEqual(rates['attract1381'], 30)
        self.assertEqual([rates['avoid'+str(i)] for i in range(1385, 1390)], [20]*5)
        self.assertNotIn('avoid1384', rates)

    def test_board_area_and_enemy_intervals(self):
        self.assertEqual(event_battles.board_enemies({}, [1100, 0, 0])[0], 1381)
        rates = {}
        puzzle_rules._hunt_bonus(rates, 120, dict(em_cnatname="周遊の縁・たぬきLV2"))
        self.assertEqual(event_battles.board_enemies(rates, [1100, 0, 0])[0], 788)
        self.assertNotEqual(event_battles.board_enemies({'avoid1381': 100}, [9999, 0, 0])[0], 1381)

    def test_distinct_encounter_reductions_combine_once_per_family(self):
        skills = [(112, dict(em_cnatname=name, em_cnat_ci=0), {}) for name in
                  ("エンカウントダウンLV3", "エンカウントダウンLV2", "エンカウントクローズLV3")]
        player = {}
        with patch("game.puzzle_rules.party_abilities", return_value=skills):
            quest_campaign.party_bonus(None, None, {}, player)
        self.assertEqual(player["encount_adjust_rate"], 10)

    def test_quest_boost_only_for_specified_objects(self):
        ally = dict(param={}, skill=[dict(em_cnattypeid=117, em_cnatname='ブースト・玉符LV3'),
                                     dict(em_cnattypeid=117, em_cnatname='ブースト・神符LV5')])
        objects = [dict(type=k, param1=1) for k in (19, 20, 21, 22)]
        with patch('game.puzzle_rules.party_abilities', return_value=[]):
            quest_campaign.boost_pickups(None, None, {}, objects, ally)
        self.assertEqual([r['param1'] for r in objects], [1, 4, 1, 6])


class BoardHuntTests(BoardEventCase):
    def test_paid_drop_frozen_and_claimed_once(self):
        with patch('game.event_battles.board_enemies', return_value=(1381, 1382)), \
             patch('game.battle_drops.secrets.randbelow', return_value=0):
            seq = self.start("sugoroku")
        waves = seq["m_battle_sequence"]["battle_sequence"]
        self.assertEqual([w["drop_array"][0]["val1"] for w in waves], [1381, 1382])
        self.assertEqual(self.start("sugoroku")["m_battle_sequence"]["return_key"],
                         seq["m_battle_sequence"]["return_key"])
        self.act("use_bp_sugoroku")
        cleared = self.clear(62003)
        self.assertEqual(len(cleared["chara_array"]), 2)
        self.assertEqual(self.clear(62003), cleared)
