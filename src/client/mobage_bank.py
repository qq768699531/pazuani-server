"""Mobage Bank callbacks. No external funds or payments."""
import json
import re

from database import core
from database.activities import Activities
from game import orders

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


def handle(db, user, action, data):
    """Game routes own fulfillment. Only unfulfilled orders may be canceled."""
    if action not in ACTIONS:
        raise ValueError("unknown bank action")
    with core.transaction(db, Activities) as tx:
        if not tx.save_exists(user):
            raise LookupError("missing save")
        if action == BALANCE:
            # Personal-server orders have no external wallet or credit.
            return dict(balance=0, callback="OnGetBalanceSuccess", message="0")

        receipt = None if action == PENDING else data.get("transaction_id")
        if action != PENDING and (not isinstance(receipt, str) or not re.fullmatch(r"local-[0-9a-f]{32}", receipt)):
            raise ValueError("invalid receipt")
        receipt, state = orders.update(tx, user, receipt, cancel=action == CANCEL,
                                       close=action == CLOSE, inspect=action == GET)

    callback = "TransactionWithDialogCompleteSuccess" if action in DIALOG else "TransactionCompleteSuccess"
    message = dict(id=receipt, items=[], comment="", state=state, published="", updated="")
    return dict(transaction_id=receipt, status="OK", callback=callback, message=json.dumps(message))
