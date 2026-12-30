"""Mobage Bank callbacks. No external funds or payments."""
import json
import re

from game import orders, player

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
    if action == BALANCE:
        if not player.save_exists(db, user):
            raise LookupError("missing save")
        # Personal-server orders have no external wallet or credit.
        return dict(balance=0, callback="OnGetBalanceSuccess", message="0")

    receipt = None if action == PENDING else data.get("transaction_id")
    if action != PENDING and (not isinstance(receipt, str) or not re.fullmatch(r"local-[0-9a-f]{32}", receipt)):
        raise ValueError("invalid receipt")
    receipt, state = orders.update(db, user, receipt, cancel=action == CANCEL,
                                   close=action == CLOSE, inspect=action == GET)

    callback = "TransactionWithDialogCompleteSuccess" if action in DIALOG else "TransactionCompleteSuccess"
    message = dict(id=receipt, items=[], comment="", state=state, published="", updated="")
    return dict(transaction_id=receipt, status="OK", callback=callback, message=json.dumps(message))
