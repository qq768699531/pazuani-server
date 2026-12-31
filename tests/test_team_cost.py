import unittest

from tools import training_balance


class TeamCostTests(unittest.TestCase):
    def test_series_chain_and_shiny_only_fill_missing_costs(self):
        from tools.mysql_definitions import seed_data
        routes = seed_data()["evolution_routes"]["rows"]
        cards = {494: (4, 8), 495: (5, 100), 496: (6, 17),
                 159: (5, 14), 379: (5, 100), 539: (6, 18), 843: (5, 100), 521: (7, 100), 520: (6, 23)}
        costs = training_balance.team_costs(cards, routes)
        self.assertEqual((costs[494], costs[496], costs[159]), (8, 17, 14))
        self.assertEqual((costs[843], costs[495], costs[521]), (16, 12, 29))
        self.assertEqual(costs[379], 16)
        cards[379] = (5, 12)
        self.assertEqual(training_balance.team_costs(cards, routes)[379], 12)
