import unittest

from tools.mysql_definitions import seed_data, SEED
from tools.character_data import stat_balance
from game.character_collection import is_artwork_only
import json


class StatBalanceTests(unittest.TestCase):
    def test_seed_fills_missing_endpoints_without_erasing_reported_hundreds(self):
        data = seed_data()
        table = data["character_parameters"]
        rows = {row[0]: dict(zip(table["columns"], row)) for row in table["rows"]}

        def stats(key):
            return tuple(rows[key][f"em_{stat}{end}"] for end in ("mini", "max") for stat in ("hp", "at", "re"))

        self.assertEqual(stats(200015)[:3], (3410, 2000, 1945))
        self.assertEqual(stats(2326), (2000, 2011, 135, 2750, 2682, 198))
        self.assertEqual(stats(2251)[:3], (1357, 1489, 72))
        self.assertEqual(stats(1664)[3:], (1523, 3032, 201))
        self.assertGreater(stats(1664)[1], 500)
        for key, index in ((19, 2), (254, 1), (728, 5), (788, 2), (458, 5), (1748, 2)):
            self.assertEqual(stats(key)[index], 100)
        self.assertEqual(stats(1381)[:3], (800, 9, 8))
        self.assertEqual(stats(3091)[:3], (1200, 18, 16))
        self.assertNotEqual(stats(379), stats(159))
        self.assertGreater(stats(379)[0], stats(159)[0])
        for key in (1665, 1673, 2968, 379, 200015):
            values = stats(key)
            self.assertEqual(rows[key]["em_hpnow"], values[0])
            self.assertTrue(all(0 < lo <= hi for lo, hi in zip(values[:3], values[3:])))
            self.assertNotEqual(values, (100,) * 6)

    def test_all_playable_models_have_ordered_growth_and_only_missing_values_change(self):
        raw = json.loads(SEED.read_bytes())
        data = seed_data()
        models = {key: model for key, model, *_ in raw["character_models"]["rows"]}
        table = raw["character_parameters"]
        cols = [table["columns"].index(field) for field in stat_balance.COLUMNS]
        hp = table["columns"].index("em_hpnow")
        for old, new in zip(table["rows"], data["character_parameters"]["rows"], strict=True):
            key = old[0]
            art = is_artwork_only(key, {"model_id": models[key]})
            for index in cols + [hp]:
                if art or old[index] != 100:
                    self.assertEqual(old[index], new[index], key)
            if not art:
                self.assertNotEqual([new[i] for i in cols[:3]], [100] * 3, key)
                self.assertEqual(new[hp], new[cols[0]], key)
                for low, high in zip(cols[:3], cols[3:]):
                    self.assertTrue(0 < new[low] <= new[high], key)

    def test_evolution_and_shiny_use_observed_endpoints_in_either_order(self):
        cards = {2296: [100] * 6, 2297: [100, 100, 100, 1818, 3066, 182],
                 2271: [100] * 6, 2326: [2222, 100, 100, 3000, 100, 100]}
        routes = [(0, 2296, "関羽＋", 5, 0, 2297, "関羽雲長＋", 6)]
        stats = stat_balance.complete(cards, routes)
        self.assertEqual(stats, stat_balance.complete(dict(reversed(cards.items())), routes))
        self.assertEqual(stats[2326], [2222, 2011, 135, 3000, 2682, 198])
        self.assertLess(sum(stats[2296][:3]), sum(stats[2297][:3]))
        self.assertLess(sum(stats[2271][:3]), sum(stats[2297][:3]))
        self.assertEqual(cards[2296], [100] * 6)
