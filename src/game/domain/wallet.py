MAX_INT = 2 ** 31 - 1


class InsufficientFunds(LookupError):
    pass


def validate_change(money, anitama):
    if any(type(value) is not int or not -MAX_INT <= value <= MAX_INT
           for value in (money, anitama)):
        raise ValueError("invalid wallet change")


def apply_change(current, money, anitama):
    old_money, old_anitama = current if current is not None else (0, 0)
    new_money, new_anitama = old_money + money, old_anitama + anitama
    if new_money < 0 or new_anitama < 0:
        raise InsufficientFunds("insufficient wallet balance")
    if new_money > MAX_INT or new_anitama > MAX_INT:
        raise OverflowError("wallet limit exceeded")
    return new_money, new_anitama
