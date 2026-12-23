from dataclasses import dataclass



MAX_INT = 2 ** 31 - 1


@dataclass(frozen=True)
class Rules:
    stamina_max: int
    stamina_interval: int
    bp_max: int
    bp_interval: int

    @property
    def stamina_storage_limit(self):
        return min(MAX_INT, 2 * self.stamina_max)

    @property
    def bp_storage_limit(self):
        # 指南 0.30：升级奖励可额外积存一整条斗志。
        return 2 * self.bp_max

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


def _advance(value, anchor, maximum, interval, now, *, limit=None):
    limit = maximum if limit is None else limit
    if not 0 <= value <= limit or now < anchor:
        raise RecoveryConflict(
            "invalid recovery state or clock",
            reason="recovery_balance_invalid" if not 0 <= value <= limit else "recovery_clock_invalid")
    if value >= maximum:
        return value, anchor
    gained = (now - anchor) // interval
    if gained >= maximum - value:
        return maximum, now
    return value + gained, anchor + gained * interval


def validate_request(rules, resource, amount):
    if (not isinstance(rules, Rules) or resource not in (None, "stamina", "bp")
            or type(amount) is not int or amount < 0
            or (resource is None and amount != 0)
            or (resource is not None and not 1 <= amount <= MAX_INT)):
        raise ValueError("invalid recovery request")


def settle(rules, existing, initial_bp, resource, amount, now):
    policy = (rules.stamina_max, rules.stamina_interval, rules.bp_max, rules.bp_interval)
    if existing is None:
        if initial_bp > rules.bp_max:
            raise RecoveryConflict("existing BP exceeds local maximum")
        stamina, stamina_anchor, bp, bp_anchor = rules.stamina_max, now, initial_bp, now
    else:
        if existing[4:] != policy:
            raise RecoveryConflict("recovery rules changed for existing save",
                                   reason="recovery_policy_mismatch")
        stamina, stamina_anchor = _advance(
            existing[0], existing[1], rules.stamina_max, rules.stamina_interval, now,
            limit=rules.stamina_storage_limit)
        bp, bp_anchor = _advance(
            existing[2], existing[3], rules.bp_max, rules.bp_interval, now, limit=rules.bp_storage_limit)
    if resource == "stamina":
        if amount > stamina:
            raise LookupError("insufficient stamina")
        if stamina >= rules.stamina_max:
            stamina_anchor = now
        stamina -= amount
    elif resource == "bp":
        if amount > bp:
            raise LookupError("insufficient BP")
        if bp >= rules.bp_max:
            bp_anchor = now
        bp -= amount
    return (stamina, stamina_anchor, bp, bp_anchor), {
        "stamina": stamina, "stamina_max": rules.stamina_max,
        "stamina_next": 0 if stamina >= rules.stamina_max else stamina_anchor + rules.stamina_interval - now,
        "stamina_full": 0 if stamina >= rules.stamina_max else (
            stamina_anchor + (rules.stamina_max - stamina) * rules.stamina_interval - now),
        "bp": bp, "bp_max": rules.bp_max,
        "bp_next": 0 if bp >= rules.bp_max else bp_anchor + rules.bp_interval - now,
        "bp_full": 0 if bp >= rules.bp_max else (
            bp_anchor + (rules.bp_max - bp) * rules.bp_interval - now),
    }
