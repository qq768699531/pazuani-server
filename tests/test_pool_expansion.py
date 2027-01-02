import unittest
from collections import Counter

from tools import initial_data


class ExpansionTests(unittest.TestCase):
    def test_original_members_and_star_share(self):
        from tools import pool_expansion as pools
        cards = pools.candidates()
        self.assertNotIn(425, cards)
        self.assertNotIn(788, cards)
        self.assertNotIn(1748, cards)
        self.assertNotIn(9497, cards)
        self.assertIn(601, cards)
        for kind, baseline in (("friend", initial_data.GUIDE_POOLS["friend"]),
                               ("rare", initial_data.GUIDE_POOLS["rare"]),
                               ("silver", initial_data.GUIDE_POOLS["silver"]),
                               ("gold", initial_data.GUIDE_POOLS["gold"]),
                               ("sengoku", initial_data.SENGOKU_ROSTER),
                               ("stepup", initial_data.STEPUP_ROSTER)):
            result = pools.expand(kind, baseline, cards)
            if kind == "silver":
                self.assertTrue(all(cards[k][2].endswith("＋") for k in result))
            self.assertGreater(len(result), len(baseline)*10)
            self.assertTrue(set(baseline) <= result.keys())
            self.assertEqual(len(set(result.values())), 1)
            stars = Counter((baseline.get(k) or cards[k][0]) for k in result)
            for star, count in Counter(baseline.values()).items():
                self.assertEqual(stars[star]*len(baseline), count*len(result))
