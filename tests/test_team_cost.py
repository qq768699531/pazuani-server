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

    def test_element_variants_and_guardian_pairs(self):
        from tools.mysql_definitions import seed_data

        cards = {m: (7, 100) for m in range(200015, 200019)}
        cards[200019] = (7, 43)
        cards[200029] = (7, 100)
        for first, low, high in ((1664, 20, 100), (1666, 19, 29), (1668, 20, 100),
                                 (1670, 100, 100), (1672, 21, 31)):
            cards[first] = (6, low)
            cards[first + 1] = (7, high)
        costs = training_balance.team_costs(cards, [])
        self.assertEqual([costs[m] for m in range(200015, 200020)], [43] * 5)
        self.assertEqual([costs[m] for m in range(1664, 1674)], [20, 30, 19, 29, 20, 30, 20, 30, 21, 31])
        self.assertEqual(costs[200029], 28)
        cards[200015] = (7, 39)
        cards[200016] = (6, 100)
        edited = training_balance.team_costs(cards, [])
        self.assertEqual(edited[200015], 39)
        self.assertNotEqual(edited[200016], 43)
        seed = seed_data()
        table = seed["character_parameters"]
        values = {r[0]: r[table["columns"].index("cost")] for r in table["rows"]}
        self.assertEqual([values[m] for m in range(200015, 200020)], [43] * 5)
        self.assertEqual([values[m] for m in range(1664, 1674)], [20, 30, 19, 29, 20, 30, 20, 30, 21, 31])
