"""Test compatibility for Mobage Bank callbacks. No external funds or payments."""
import json
import re

import database.activities

BALANCE = "Mobage.Bank.Account.GetBalance"
DEBIT = "MobageBankDebit."
CONTINUE = DEBIT + "continueTransaction"
PENDING = DEBIT + "GetPendingTransaction"
GET = DEBIT + "GetTransaction"
CANCEL = DEBIT + "CancelTransaction"
CLOSE = DEBIT + "CloseTransaction"
OPEN = DEBIT + "OpenTransaction"
DIALOG = {CONTINUE, DEBIT + "ContinueTransaction"}
ACTIONS = frozenset({BALANCE, PENDING, GET, CANCEL, CLOSE, OPEN, *DIALOG})
TEST_BALANCE = 100_000


def _order(tx, user, action, data):
    receipt = data.get("transaction_id")
    if action == PENDING:
        receipt = None
    elif not isinstance(receipt, str) or not re.fullmatch(r"local-[0-9a-f]{32}", receipt):
        raise ValueError("invalid test receipt")
    order = tx.bank_order(user, receipt)
    if order:
        return order
    costume = tx.snapshot(user, "costume_bill")
    if costume and (receipt is None or costume["id"] == receipt):
        return costume["id"], "costume", "open"
    if receipt and tx.value(user, "costume.closed." + receipt):
        return receipt, "costume", "closed"
    if receipt and tx.value(user, "costume.canceled." + receipt):
        return receipt, "costume", "canceled"
    raise LookupError("no matching test order")


def handle(db, user, action, data):
    """Game routes own fulfillment. Only unfulfilled orders may be canceled."""
    if action not in ACTIONS:
        raise ValueError("unknown bank action")
    with database.activities.transaction(db) as tx:
        if not tx.save_exists(user):
            raise LookupError("missing save")
        if action == BALANCE:
            return dict(balance=TEST_BALANCE, callback="OnGetBalanceSuccess", message=str(TEST_BALANCE))

        receipt, mode, state = _order(tx, user, action, data)
        if action == CANCEL:
            if mode == "item" or state == "closed":
                raise LookupError("already fulfilled")
            if state == "open":
                if mode == "costume":
                    tx.store(user, "costume_bill", None)
                    tx.put(user, "costume.canceled." + receipt, 1)
                else:
                    tx.put(user, "bank.canceled." + receipt, 1)
                state = "canceled"
        elif action == CLOSE and state == "open":
            if mode != "item":
                raise LookupError("not yet fulfilled")
            tx.put(user, "item.applied." + receipt, 1)
            state = "closed"
        elif action != GET and state == "canceled":
            raise LookupError("order canceled")

    callback = "TransactionWithDialogCompleteSuccess" if action in DIALOG else "TransactionCompleteSuccess"
    message = dict(id=receipt, items=[], comment="Test", state=state, published="", updated="")
    return dict(transaction_id=receipt, status="OK", callback=callback, message=json.dumps(message))
