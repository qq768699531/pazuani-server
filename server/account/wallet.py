"""测试账号的共享余额；初始余额为测试规则。"""

import database
import database.wallet
MAX_INT = 2 ** 31 - 1


class InsufficientFunds(LookupError):
    pass


def initialize(db):
    database.wallet.initialize_wallets(db)


def balance(db, user_id):
    row = database.wallet.read_wallet_balance(db, user_id)
    return None if row is None else {"money": row[0], "anitama": row[1]}


def change(transaction, user_id, *, money=0, anitama=0):
    """Apply trusted deltas within the caller's existing write transaction.

    The caller owns authorization, idempotency, and commit or rollback.
    """
    if any(type(value) is not int or not -MAX_INT <= value <= MAX_INT
           for value in (money, anitama)):
        raise ValueError("invalid wallet change")
    if not transaction.save_exists(user_id):
        raise LookupError("player save not found")

    current = transaction.wallet_balance(user_id)
    old_money, old_anitama = current if current is not None else (0, 0)
    new_money, new_anitama = old_money + money, old_anitama + anitama
    if new_money < 0 or new_anitama < 0:
        raise InsufficientFunds("insufficient wallet balance")
    if new_money > MAX_INT or new_anitama > MAX_INT:
        raise OverflowError("wallet limit exceeded")
    if current is None:
        if money or anitama:
            transaction.create_wallet(user_id, new_money, new_anitama)
    elif money or anitama:
        transaction.update_wallet_balance(user_id, new_money, new_anitama)
    return {"money": new_money, "anitama": new_anitama}
