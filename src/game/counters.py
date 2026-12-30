"""活动计数受客户端整数范围和各玩法上限约束。"""

from game.domain.numeric_rules import MAX_CLIENT_INT, is_client_int


def put(tx, user, key, value):
    if not is_client_int(value):
        raise OverflowError("invalid activity value")
    tx.put(user, key, value)
    return value


def add(tx, user, key, amount, cap=MAX_CLIENT_INT):
    return put(tx, user, key, min(cap, tx.value(user, key) + amount))


def rank(tx, key, score):
    # 零分不上榜，同分并列。显示的分数与用于排名的分数必须相同。
    return 1 + tx.count_above(key, score) if score else 0
