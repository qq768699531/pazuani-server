import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

import database
import database.inventory
from tests.mysql_instance import test_db
from game import wallet
from . import fixtures


class WalletChangeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = test_db(directory.name)
        fixtures.create_saves(self.db, [("a", 1), ("b", 2)])
        wallet.initialize(self.db)

    def change(self, user_id, **deltas):
        with database.inventory.inventory_transaction(self.db, write=True) as transaction:
            result = wallet.change(transaction, user_id, **deltas)
            transaction.commit()
            return result

    def test_credit_debit_and_user_isolation(self):
        self.assertEqual(self.change("a", money=12, anitama=5),
                         {"money": 12, "anitama": 5})
        self.assertEqual(self.change("a", money=-7, anitama=-2),
                         {"money": 5, "anitama": 3})
        self.assertEqual(wallet.balance(self.db, "b"), {"money": 0, "anitama": 0})

    def test_rejections_do_not_change_either_balance(self):
        self.change("a", money=10, anitama=wallet.MAX_INT)
        for deltas, error in (
                ({"money": True}, ValueError),
                ({"anitama": wallet.MAX_INT + 1}, ValueError),
                ({"money": -11}, wallet.InsufficientFunds),
                ({"money": -1, "anitama": 1}, OverflowError)):
            with self.subTest(deltas=deltas), self.assertRaises(error):
                self.change("a", **deltas)
        self.assertEqual(wallet.balance(self.db, "a"),
                         {"money": 10, "anitama": wallet.MAX_INT})
        with self.assertRaises(LookupError):
            self.change("missing", money=1)

    def test_failure_after_change_rolls_back(self):
        self.change("a", money=8, anitama=2)
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with database.inventory.inventory_transaction(self.db, write=True) as transaction:
                wallet.change(transaction, "a", money=4, anitama=-1)
                raise RuntimeError("abort")
        self.assertEqual(wallet.balance(self.db, "a"), {"money": 8, "anitama": 2})

    def test_concurrent_debits_do_not_overspend(self):
        self.change("a", money=10)

        def spend(_):
            try:
                return self.change("a", money=-10)
            except wallet.InsufficientFunds:
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(spend, range(2)))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(wallet.balance(self.db, "a"), {"money": 0, "anitama": 0})


if __name__ == "__main__":
    unittest.main()
