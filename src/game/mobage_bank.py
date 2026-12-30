"""Mobage Bank callbacks. No external funds or payments."""
import json
import re

import database.activities
from game import gacha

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


def _order(tx, user, action, data):
    receipt = data.get("transaction_id")
    if action == PENDING:
        receipt = None
    elif not isinstance(receipt, str) or not re.fullmatch(r"local-[0-9a-f]{32}", receipt):
        raise ValueError("invalid receipt")
    order = tx.bank_order(user, receipt)
    while order and order[1] in ("boss_gacha", "gacha", "stepup_gacha", "item", "costume"):
        if order[1] == "boss_gacha" and order[2] == "open" and action != CANCEL:
            _, _, target = tx.lookup(user, order[0], order[1])
            try:
                gacha.capture_for(tx, user, target, None, receipt=order[0])
            except gacha.BossUnavailable:
                if action != PENDING:
                    raise
                # The SDK requests the oldest pending transaction. A superseded
                # encounter must not hide the active encounter's receipt.
                tx.put(user, "bank.canceled." + order[0], 1)
                order = tx.bank_order(user, None)
                continue
        return order
    raise LookupError("no matching order")


def handle(db, user, action, data):
    """Game routes own fulfillment. Only unfulfilled orders may be canceled."""
    if action not in ACTIONS:
        raise ValueError("unknown bank action")
    with database.activities.transaction(db) as tx:
        if not tx.save_exists(user):
            raise LookupError("missing save")
        if action == BALANCE:
            # Personal-server orders have no external wallet or credit.
            return dict(balance=0, callback="OnGetBalanceSuccess", message="0")

        receipt, _, state = _order(tx, user, action, data)
        if action == CANCEL:
            if state == "closed":
                raise LookupError("already fulfilled")
            if state == "open":
                tx.put(user, "bank.canceled." + receipt, 1)
                state = "canceled"
        elif action == CLOSE and state == "open":
            raise LookupError("not yet fulfilled")
        elif action != GET and state == "canceled":
            raise LookupError("order canceled")

    callback = "TransactionWithDialogCompleteSuccess" if action in DIALOG else "TransactionCompleteSuccess"
    message = dict(id=receipt, items=[], comment="", state=state, published="", updated="")
    return dict(transaction_id=receipt, status="OK", callback=callback, message=json.dumps(message))
