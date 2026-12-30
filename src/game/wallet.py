"""余额变更与发放、消费使用同一事务，失败时整组回滚。"""

from database import core, player_queries
from game.domain.numeric_rules import MAX_CLIENT_INT as MAX_INT


class InsufficientFunds(LookupError):
    pass


def balance(db, user_id):
    with core.read(db) as connection:
        row = player_queries.balance(connection, user_id)
    return None if row is None else {"money": row[0] or 0, "anitama": row[1] or 0}


def change(transaction, user_id, *, money=0, anitama=0):
    if any(type(value) is not int or not -MAX_INT <= value <= MAX_INT for value in (money, anitama)):
        raise ValueError("invalid wallet change")
    if not transaction.save_exists(user_id):
        raise LookupError("player save not found")
    current = transaction.wallet_balance(user_id)
    return apply_change(transaction, user_id, current, money, anitama)


def replace(transaction, user_id, values):
    fields = ("money", "anitama")
    if (not isinstance(values, dict) or set(values) != {*fields, "expected"}
            or any(type(values[k]) is not int or not 0 <= values[k] <= MAX_INT for k in fields)):
        raise ValueError("invalid wallet")
    current = transaction.wallet_balance(user_id)
    if current is None:
        raise LookupError("wallet not found")
    expected = values["expected"]
    if (not isinstance(expected, dict) or set(expected) != set(fields)
            or any(type(v) is not int or not 0 <= v <= MAX_INT for v in expected.values())):
        raise ValueError("invalid expected wallet")
    if current != (expected["money"], expected["anitama"]):
        raise ValueError("wallet changed since it was loaded")
    return apply_change(transaction, user_id, current, values["money"] - current[0], values["anitama"] - current[1])


def apply_change(transaction, user_id, current, money, anitama):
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
