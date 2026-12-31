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
            flat = all(old[i] == old[j] for i, j in zip(cols[:3], cols[3:]))
            for index in cols + [hp]:
                if not art and flat and index in cols[3:]:
                    continue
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

    def test_flat_growth_keeps_reported_caps_and_reaches_each_endpoint(self):
        from game.character_growth import player_rates
        from game.domain.numeric_rules import single_precision
        data = seed_data()
        table = data["character_parameters"]
        models = {key: model for key, model, *_ in data["character_models"]["rows"]
                  if not is_artwork_only(key, {"model_id": model})}
        rows = {models[r[0]]: dict(zip(table["columns"], r)) for r in table["rows"] if r[0] in models}
        fixed = set()
        for model, row in rows.items():
            low, high = (tuple(row[k] for k in cols)
                         for cols in (stat_balance.COLUMNS[:3], stat_balance.COLUMNS[3:]))
            if low == high:
                fixed.add(model)
            rates = row | player_rates(row)
            for i, stat in enumerate(("hp", "at", "re")):
                gain = single_precision(rates[f"em_{stat}rate"] * (row["em_maxlv"] - 1))
                self.assertEqual(low[i] + int(gain), high[i], (model, stat))
        self.assertEqual(fixed, {5027, 10018})
        self.assertEqual(rows[173]["em_remax"], 194)
        self.assertGreater(rows[173]["em_hpmax"], 2855)
        self.assertEqual(rows[84]["em_hpmax"], 1122)
        self.assertGreater(rows[45]["em_atmax"], 31)
        for model in range(200015, 200019):
            for k in stat_balance.COLUMNS:
                self.assertEqual(rows[model][k], rows[200019][k])

    def test_growth_respects_manual_rates_and_keeps_shiny_and_evolution_order(self):
        data = json.loads(SEED.read_bytes())
        table = data["character_parameters"]
        rows = {r[0]: r for r in table["rows"]}
        cols = table["columns"]
        rows[45][cols.index("em_hprate")] = 0.5
        for key in ("em_atmini", "em_atmax"):
            rows[49][cols.index(key)] = 777
        old = [rows[k][:] for k in (45, 49)]
        stat_balance.initialize(data)
        self.assertEqual(old, [rows[k] for k in (45, 49)])

        def total(model):
            return sum(rows[model][cols.index(k)] for k in stat_balance.COLUMNS[3:])

        for base, stronger in ((61, 62), (716, 732), (717, 733), (872, 877), (882, 887)):
            self.assertLess(total(base), total(stronger))
        self.assertLess(rows[887][cols.index("em_hpmax")], 2 * rows[882][cols.index("em_hpmax")])

    def test_level_caps_preserve_records_and_resolve_missing_forms(self):
        raw = json.loads(SEED.read_bytes())
        data = seed_data()
        table = data["character_parameters"]
        col = table["columns"].index("em_maxlv")
        models = {k: m for k, m, *_ in data["character_models"]["rows"]}
        caps = {}
        for old, new in zip(raw["character_parameters"]["rows"], table["rows"], strict=True):
            model = models[new[0]]
            art = is_artwork_only(new[0], {"model_id": model})
            if art or old[col] != 100:
                self.assertEqual(new[col], old[col], model)
            if not art:
                self.assertTrue(1 < new[col] < 100, model)
                caps[model] = new[col]
        for model, level in {1: 20, 2: 40, 3: 60, 4: 80, 1495: 35, 1621: 50, 1349: 80,
                             1365: 85, 479: 60, 424: 30, 1381: 15, 3091: 30,
                             8529: 15, 8530: 20, 8531: 15, 5027: 40, 10018: 40}.items():
            self.assertEqual(caps[model], level, model)
        self.assertEqual(caps[8378], caps[7874])
        self.assertEqual(caps[8378], caps[7865] + 5)
        for model in (1665, 1667, 1669, 1671, 1673, *range(200015, 200020)):
            self.assertEqual(caps[model], 99, model)
