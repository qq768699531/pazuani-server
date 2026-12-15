"""自建本地士气、斗志计时规则；不代表原版服务器。"""

from dataclasses import dataclass

import database
import server_clock


MAX_INT = 2 ** 31 - 1


@dataclass(frozen=True)
class Rules:
    stamina_max: int
    stamina_interval: int
    bp_max: int
    bp_interval: int

    def __post_init__(self):
        if any(type(value) is not int or not 1 <= value <= MAX_INT for value in (
                self.stamina_max, self.stamina_interval, self.bp_max, self.bp_interval)):
            raise ValueError("invalid recovery rules")
        if (self.stamina_max * self.stamina_interval > MAX_INT
                or self.bp_max * self.bp_interval > MAX_INT):
            raise ValueError("recovery duration exceeds client range")
        for interval in (self.stamina_interval, self.bp_interval):
            if interval > 3600 or 3600 // (3600 // interval) != interval:
                raise ValueError("recovery interval cannot be represented by client rate")


class RecoveryConflict(Exception):
    def __init__(self, message, *, reason="recovery_conflict"):
        self.reason = reason
        super().__init__(message)


def load_rules(environ):
    names = ("PAZUANI_TEST_STAMINA_MAX", "PAZUANI_TEST_STAMINA_INTERVAL",
             "PAZUANI_TEST_BP_MAX", "PAZUANI_TEST_BP_INTERVAL")
    values = [environ.get(name) for name in names]
    if not any(value is not None for value in values):
        return None
    if any(value is None or not value.isascii() or not value.isdecimal() for value in values):
        raise ValueError("all local recovery rules are required")
    return Rules(*(int(value) for value in values))


def initialize(db):
    database.initialize_recovery(db)


def _advance(value, anchor, maximum, interval, now):
    if not 0 <= value <= maximum or now < anchor:
        raise RecoveryConflict(
            "invalid recovery state or clock",
            reason="recovery_balance_invalid" if not 0 <= value <= maximum else "recovery_clock_invalid")
    if value == maximum:
        return value, anchor
    gained = (now - anchor) // interval
    if gained >= maximum - value:
        return maximum, now
    return value + gained, anchor + gained * interval


def _validate_request(rules, resource, amount):
    if (not isinstance(rules, Rules) or resource not in (None, "stamina", "bp")
            or type(amount) is not int or amount < 0
            or (resource is None and amount != 0)
            or (resource is not None and not 1 <= amount <= MAX_INT)):
        raise ValueError("invalid recovery request")


def update(db, user_id, rules, *, resource=None, amount=0, now=None):
    """教程完成后读取或消耗本地资源；不作为客户端直接授权的扣款接口。"""
    _validate_request(rules, resource, amount)
    with database.recovery_transaction(db) as transaction:
        return update_in_transaction(transaction, user_id, rules, resource=resource, amount=amount, now=now)


def initialize_in_transaction(transaction, user_id, rules, stamina, bp, *, now=None):
    if (not isinstance(rules, Rules) or type(stamina) is not int or type(bp) is not int
            or not 0 <= stamina <= rules.stamina_max or not 0 <= bp <= rules.bp_max):
        raise ValueError("invalid initial recovery state")
    now = server_clock.unix_seconds() if now is None else now
    if type(now) is not int or not 0 <= now <= MAX_INT:
        raise ValueError("invalid recovery time")
    if transaction.read(user_id) is not None:
        raise RecoveryConflict("recovery state already initialized")
    transaction.save(user_id, stamina, now, bp, now, (
        rules.stamina_max, rules.stamina_interval, rules.bp_max, rules.bp_interval))


def increase_stamina_limit_in_transaction(transaction, user_id, old_rules, new_rules, *, now=None):
    """由统帅升级事务显式调用，不发放上限差额或改变进行中的恢复计时。"""
    if (not isinstance(old_rules, Rules) or not isinstance(new_rules, Rules)
            or new_rules.stamina_max <= old_rules.stamina_max
            or (old_rules.stamina_interval, old_rules.bp_max, old_rules.bp_interval)
            != (new_rules.stamina_interval, new_rules.bp_max, new_rules.bp_interval)):
        raise ValueError("invalid stamina cap transition")
    now = server_clock.unix_seconds() if now is None else now
    if type(now) is not int or not 0 <= now <= MAX_INT:
        raise ValueError("invalid recovery time")
    existing = transaction.read(user_id)
    if existing is None:
        raise LookupError("recovery state unavailable")
    old_policy = (old_rules.stamina_max, old_rules.stamina_interval,
                  old_rules.bp_max, old_rules.bp_interval)
    new_policy = (new_rules.stamina_max, new_rules.stamina_interval,
                  new_rules.bp_max, new_rules.bp_interval)
    if now < existing[1] or now < existing[3]:
        raise RecoveryConflict("invalid recovery clock")
    if existing[4:] == new_policy:
        return
    if (existing[4:] != old_policy or not 0 <= existing[0] <= old_rules.stamina_max
            or not 0 <= existing[2] <= old_rules.bp_max):
        raise RecoveryConflict("invalid recovery state or policy transition")
    stamina, anchor = existing[0], existing[1]
    if now - anchor >= (old_rules.stamina_max - stamina) * old_rules.stamina_interval:
        stamina, anchor = old_rules.stamina_max, now
    transaction.save(user_id, stamina, anchor, existing[2], existing[3], old_policy)
    transaction.increase_stamina_cap(user_id, old_policy, new_rules.stamina_max)


def update_in_transaction(transaction, user_id, rules, *, resource=None, amount=0, now=None):
    """在调用方持有的写事务中更新资源；调用方负责提交或回滚整个事务。"""
    _validate_request(rules, resource, amount)
    policy = (rules.stamina_max, rules.stamina_interval, rules.bp_max, rules.bp_interval)
    now = server_clock.unix_seconds() if now is None else now
    if type(now) is not int or not 0 <= now <= MAX_INT:
        raise ValueError("invalid recovery time")
    if not transaction.save_exists(user_id):
        return None
    existing = transaction.read(user_id)
    if existing is None:
        row = transaction.initial_bp(user_id)
        if row is None:
            return None
        if row[0] > rules.bp_max:
            raise RecoveryConflict("existing BP exceeds local maximum")
        stamina, stamina_anchor, bp, bp_anchor = rules.stamina_max, now, row[0], now
    else:
        if existing[4:] != policy:
            raise RecoveryConflict("recovery rules changed for existing save",
                                   reason="recovery_policy_mismatch")
        stamina, stamina_anchor = _advance(
            existing[0], existing[1], rules.stamina_max, rules.stamina_interval, now)
        bp, bp_anchor = _advance(
            existing[2], existing[3], rules.bp_max, rules.bp_interval, now)
    if resource == "stamina":
        if amount > stamina:
            raise LookupError("insufficient stamina")
        if stamina == rules.stamina_max:
            stamina_anchor = now
        stamina -= amount
    elif resource == "bp":
        if amount > bp:
            raise LookupError("insufficient BP")
        if bp == rules.bp_max:
            bp_anchor = now
        bp -= amount
    transaction.save(user_id, stamina, stamina_anchor, bp, bp_anchor, policy)
    return {
        "stamina": stamina, "stamina_max": rules.stamina_max,
        "stamina_next": 0 if stamina == rules.stamina_max else stamina_anchor + rules.stamina_interval - now,
        "stamina_full": 0 if stamina == rules.stamina_max else (
            stamina_anchor + (rules.stamina_max - stamina) * rules.stamina_interval - now),
        "bp": bp, "bp_max": rules.bp_max,
        "bp_next": 0 if bp == rules.bp_max else bp_anchor + rules.bp_interval - now,
        "bp_full": 0 if bp == rules.bp_max else (
            bp_anchor + (rules.bp_max - bp) * rules.bp_interval - now),
    }
