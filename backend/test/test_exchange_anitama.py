import unittest

import database.activities
import evolution_inventory
import wallet
from . import test_simulated_routes


class ExchangeAnitamaTests(unittest.TestCase):
    setUp = test_simulated_routes.SimulationTests.setUp
    post = test_simulated_routes.SimulationTests.post

    def offers(self, page, user="1"):
        return self.post("request_exchange_anitama", user, exchange_type=page)["m_exchange_list"]

    def test_fresh_tabs_and_repeated_exchange_are_independent(self):
        evolution_inventory.initialize(self.db)
        pages = [self.offers(page) for page in range(3)]
        keys = set()
        for page, rows in enumerate(pages):
            self.assertTrue(rows)
            for row in rows:
                self.assertNotIn(row["em_id"], keys)
                keys.add(row["em_id"])
                self.assertEqual(row["em_exchange_type"], page)
                self.assertEqual(row["item_exchange_num"], 0)
                self.assertEqual(row["em_item_limit"], -1)
                self.assertTrue(row["new_flag"])
        with database.activities.transaction(self.db) as tx:
            wallet.change(tx, "1", anitama=300)
        for page, rows in enumerate(pages):
            for count in (1, 2):
                self.post("request_exchange_anitama_execute", em_id=rows[0]["em_id"])
                updated = self.offers(page)
                self.assertEqual(updated[0]["item_exchange_num"], count)
                self.assertEqual(updated[0]["em_item_limit"], -1)
                self.assertFalse(updated[0]["new_flag"])
                self.assertEqual(updated[1:], rows[1:])
            self.assertEqual(self.offers(page, "2"), rows)
        material, = evolution_inventory.stock(self.db, "1")["item_array"]
        self.assertEqual((material["evo_item_id"], material["evo_item_num"]),
                         (pages[1][0]["em_item_id"], 2))
        with database.activities.transaction(self.db) as tx:
            self.assertEqual(tx.item_count("1", pages[2][0]["em_item_id"]), 2)

    def test_invalid_page_and_failed_exchange_leave_counters_untouched(self):
        self.post("request_exchange_anitama", exchange_type=3, http=400)
        self.post("request_exchange_anitama", exchange_type=True, http=400)
        with database.activities.transaction(self.db) as tx:
            wallet.change(tx, "1", anitama=-tx.wallet_balance("1")[1])
        before = self.offers(2)
        self.post("request_exchange_anitama_execute", em_id=before[0]["em_id"], expected=2013)
        self.post("request_exchange_anitama_execute", em_id=9999999, expected=2013)
        self.assertEqual(self.offers(2), before)
