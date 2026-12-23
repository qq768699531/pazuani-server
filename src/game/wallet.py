"""测试账号的共享余额；初始余额为测试规则。"""

import database.wallet
from game.domain.wallet import MAX_INT, InsufficientFunds, apply_change, validate_change


def initialize(db):
    database.wallet.initialize_wallets(db)


def balance(db, user_id):
    row = database.wallet.read_wallet_balance(db, user_id)
    return None if row is None else {"money": row[0], "anitama": row[1]}


def change(transaction, user_id, *, money=0, anitama=0):
    """Apply trusted deltas within the caller's existing write transaction.

    The caller owns authorization, idempotency, and commit or rollback.
    """
    validate_change(money, anitama)
    if not transaction.save_exists(user_id):
        raise LookupError("player save not found")

    current = transaction.wallet_balance(user_id)
    new_money, new_anitama = apply_change(current, money, anitama)
    if current is None:
        if money or anitama:
            transaction.create_wallet(user_id, new_money, new_anitama)
    elif money or anitama:
        transaction.update_wallet_balance(user_id, new_money, new_anitama)
    return {"money": new_money, "anitama": new_anitama}
