import json
import tempfile
import database.gacha
import unittest

import database.activities
from tests.mysql_instance import test_db
from game import mobage_bank
from . import fixtures


class MobageBankTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = test_db(directory.name)
        database.gacha.initialize_gacha(self.db)
        fixtures.create_saves(self.db, [("1", 41), ("2", 73)])

    def confirm(self, receipt, user="1"):
        return mobage_bank.handle(self.db, user, mobage_bank.CONTINUE, {"transaction_id": receipt})

    def test_bank_acknowledges_only_owned_orders_without_applying_them(self):
        for index, mode in enumerate(("item", "gacha", "boss_gacha", "stepup_gacha")):
            receipt = f"local-{index:032x}"
            with database.activities.transaction(self.db) as tx:
                tx.record("1", receipt, None, (mode, 1, 1, 73), 100)
            with self.assertRaises(LookupError):
                self.confirm(receipt, "2")
            if mode != "boss_gacha":
                with self.assertRaises(LookupError):
                    self.confirm(receipt)
                continue
            for _ in range(2):
                response = self.confirm(receipt)
                self.assertEqual(response["callback"], "TransactionWithDialogCompleteSuccess")
                self.assertEqual(json.loads(response["message"])["id"], receipt)
            with database.activities.transaction(self.db) as tx:
                self.assertEqual(tx.value("1", "item.applied." + receipt), 0)
        balance = mobage_bank.handle(self.db, "1", mobage_bank.BALANCE, {})
        self.assertEqual(balance, dict(balance=100000, callback="OnGetBalanceSuccess", message="100000"))

    def test_cancel_and_close_respect_fulfillment_and_retry(self):
        def invoke(action):
            result = mobage_bank.handle(self.db, "1", action, {"transaction_id": receipt})
            self.assertEqual(result["callback"], "TransactionCompleteSuccess")
            return json.loads(result["message"])["state"]

        receipt = "local-" + "a" * 32
        with database.activities.transaction(self.db) as tx:
            tx.record("1", receipt, None, ("boss_gacha", 1, 1, 73), 100)
        self.assertEqual(invoke(mobage_bank.PENDING), "open")
        with self.assertRaises(LookupError):
            invoke(mobage_bank.CLOSE)
        self.assertEqual(invoke(mobage_bank.CANCEL), "canceled")
        self.assertEqual(invoke(mobage_bank.GET), "canceled")
        with database.activities.transaction(self.db) as tx:
            self.assertIsNone(tx.lookup("1", receipt, "boss_gacha"))
            self.assertIsNone(tx.receipt("1", None, ("boss_gacha", 1, 1, 73), 0))
        for action in (mobage_bank.PENDING, mobage_bank.OPEN, mobage_bank.CONTINUE):
            with self.assertRaises(LookupError):
                invoke(action)

        receipt = "local-" + "b" * 32
        with database.activities.transaction(self.db) as tx:
            tx.record("1", receipt, None, ("item", 1, 1, -1), 100)
        with self.assertRaises(LookupError):
            invoke(mobage_bank.CANCEL)
        with self.assertRaises(LookupError):
            invoke(mobage_bank.CLOSE)

    def test_unverified_costume_order_is_never_confirmed(self):
        receipt = "local-" + "d" * 32
        with database.activities.transaction(self.db) as tx:
            tx.store("1", "costume_bill", {"id": receipt})
        with self.assertRaises(LookupError):
            self.confirm(receipt)
        with self.assertRaises(LookupError):
            self.confirm(receipt, "2")
        with database.activities.transaction(self.db) as tx:
            tx.store("1", "costume_bill", None)
        with self.assertRaises(LookupError):
            self.confirm(receipt)

    def test_rejects_unknown_orders_invalid_input_and_missing_saves(self):
        for value in (None, 1, "", "unrelated-receipt"):
            with self.assertRaises(ValueError):
                self.confirm(value)
        with self.assertRaises(LookupError):
            self.confirm("local-" + "e" * 32)
        with self.assertRaises(LookupError):
            mobage_bank.handle(self.db, "missing", mobage_bank.BALANCE, {})
        with self.assertRaises(ValueError):
            mobage_bank.handle(self.db, "1", "other", {})
