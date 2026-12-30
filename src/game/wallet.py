"""余额变更与发放、消费使用同一事务，失败时整组回滚。"""

from database import core, player_queries
from game.domain.numeric_rules import MAX_CLIENT_INT as MAX_INT


class InsufficientFunds(LookupError):
    pass


def balance(db, user_id):
    with core.connect(db) as connection:
        row = connection.execute(player_queries.balance(user_id)).fetchone()
    return None if row is None else {"money": row[0], "anitama": row[1]}


def change(transaction, user_id, *, money=0, anitama=0):
    if any(type(value) is not int or not -MAX_INT <= value <= MAX_INT for value in (money, anitama)):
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
    if money or anitama:
        if current is None:
            transaction.create_wallet(user_id, new_money, new_anitama)
        else:
            transaction.update_wallet_balance(user_id, new_money, new_anitama)
    return {"money": new_money, "anitama": new_anitama}
