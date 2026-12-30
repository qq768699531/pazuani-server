"""自建本地士气、斗志计时规则；不代表原版服务器。"""

from game import server_clock
from game.domain.numeric_rules import is_client_int
from game.domain.recovery import RecoveryConflict, Rules, settle, validate_request


def _time(now):
    now = server_clock.unix_seconds() if now is None else now
    if not is_client_int(now):
        raise ValueError("invalid recovery time")
    return now


def initialize_in_transaction(transaction, user_id, rules, stamina, bp, *, now=None):
    if (not isinstance(rules, Rules) or type(stamina) is not int or type(bp) is not int
            or not 0 <= stamina <= rules.stamina_max or not 0 <= bp <= rules.bp_max):
        raise ValueError("invalid initial recovery state")
    now = _time(now)
    if transaction.read(user_id) is not None:
        raise RecoveryConflict("recovery state already initialized")
    transaction.save(user_id, stamina, now, bp, now, rules.policy)


# [玩家反馈](../../docs/V63000_PLAYER_FEEDBACK.md) 只支持同上限升级时叠加。上限增长时不补差额是项目决定。
def increase_stamina_limit_in_transaction(transaction, user_id, old_rules, new_rules, *, now=None):
    """由统帅升级事务显式调用，不发放上限差额或改变进行中的恢复计时。"""
    if (not isinstance(old_rules, Rules) or not isinstance(new_rules, Rules)
            or new_rules.stamina_max <= old_rules.stamina_max
            or (old_rules.stamina_interval, old_rules.bp_max, old_rules.bp_interval)
            != (new_rules.stamina_interval, new_rules.bp_max, new_rules.bp_interval)):
        raise ValueError("invalid stamina cap transition")
    now = _time(now)
    existing = transaction.read(user_id)
    if existing is None:
        raise LookupError("recovery state unavailable")
    if now < existing[1] or now < existing[3]:
        raise RecoveryConflict("invalid recovery clock")
    if existing[4:] == new_rules.policy:
        return
    if (existing[4:] != old_rules.policy or not 0 <= existing[0] <= old_rules.stamina_storage_limit
            or not 0 <= existing[2] <= old_rules.bp_storage_limit):
        raise RecoveryConflict("invalid recovery state or policy transition")
    stamina, anchor = existing[0], existing[1]
    if now - anchor >= (old_rules.stamina_max - stamina) * old_rules.stamina_interval:
        stamina, anchor = max(stamina, old_rules.stamina_max), now
    transaction.save(user_id, stamina, anchor, existing[2], existing[3], old_rules.policy)
    transaction.increase_stamina_cap(user_id, old_rules.policy, new_rules.stamina_max)


def update_in_transaction(transaction, user_id, rules, *, resource=None, amount=0, now=None):
    """在调用方持有的写事务中更新资源；调用方负责提交或回滚整个事务。"""
    validate_request(rules, resource, amount)
    now = _time(now)
    if not transaction.save_exists(user_id):
        return None
    existing = transaction.read(user_id)
    if existing is None:
        return None
    state, snapshot = settle(rules, existing, resource, amount, now)
    transaction.save(user_id, *state, rules.policy)
    return snapshot
