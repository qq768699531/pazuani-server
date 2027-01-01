"""Persisted commander XP with provisional, configuration-driven progression."""

import re

from game import numeric_rules, recovery, server_clock
from game.domain.experience import ExperienceCurve
from game.domain.numeric_rules import MAX_CLIENT_INT, stamina_cap_for_commander_level


def _curve(rules):
    return ExperienceCurve(**rules["experience_formula"])


def client_level_end(threshold):
    # MyPageResult 0x5E9F48：累计经验达到 pl_nextexp + 1 才升级。
    if threshold > MAX_CLIENT_INT:
        raise OverflowError("commander level exceeds client experience range")
    return max(0, threshold - 1)


def position(transaction, user_id, rules):
    experience = transaction.commander_experience(user_id)
    if experience is None:
        raise LookupError("commander experience unavailable")
    return _curve(rules).gain(experience, 0)


def limits(level, rules):
    # docs/VIDEO_923.md：分段拟合，保留前 200 级原有编队预算。
    cost, friends = rules["max_team_cost"], rules["max_friends"]
    steps = (min(level, 200) // cost["interval"]
             + max(0, min(level, 450) - 200) // 3
             + max(0, level - 450) // 4)
    return {
        "pl_maxcost": min(cost["cap"], cost["base"] + steps * cost["per_level"]),
        "pl_maxfriend": min(friends["cap"], friends["base"] + (level - 1) * friends["per_level"]),
    }


def recovery_rules(level, rules):
    return recovery.Rules(
        stamina_cap_for_commander_level(level, rules),
        rules["stamina_seconds_per_point"], rules["bp_cap"], rules["bp_seconds_per_point"])


def battle_level(level, commander_rules, resource_rules):
    end = _curve(commander_rules).threshold(level + 1)
    return dict(pl_lv=level, pl_nextexp=client_level_end(end),
                pl_maxconsumption=stamina_cap_for_commander_level(level, resource_rules),
                **limits(level, commander_rules))


def award_in_transaction(transaction, user_id, amount, commander_rules, resource_rules, *, now=None):
    """Call within the same transaction as the reward and its idempotency record."""
    previous = position(transaction, user_id, commander_rules)
    current = _curve(commander_rules).gain(previous.experience, amount)
    client_level_end(current.next_experience)
    old_rules = recovery_rules(previous.level, resource_rules)
    new_rules = recovery_rules(current.level, resource_rules)
    gained = current.level - previous.level
    if gained and transaction.read(user_id) is not None:
        now = server_clock.unix_seconds() if now is None else now
        state = recovery.update_in_transaction(transaction, user_id, old_rules, now=now)
        if old_rules.stamina_max != new_rules.stamina_max:
            recovery.increase_stamina_limit_in_transaction(
                transaction, user_id, old_rules, new_rules, now=now)
        # 跨级按每级加三点，先结算自然恢复，再发奖励。
        bp = min(new_rules.bp_storage_limit, state["bp"] + gained * 3)
        stamina, anchor, _, _, *policy = transaction.read(user_id)
        # B06 confirms a single level with an unchanged natural cap.
        if gained == 1 and old_rules.stamina_max == new_rules.stamina_max:
            stamina = min(new_rules.stamina_storage_limit, stamina + new_rules.stamina_max)
            anchor = now
        transaction.save(user_id, stamina, anchor, bp, now, tuple(policy))
    transaction.save_commander_experience(user_id, current.experience)
    return current


def edit_progress(transaction, user_id, values, changes):
    text = values["experience"]
    if not isinstance(text, str) or not re.fullmatch(r"0|[1-9][0-9]{0,4095}", text):
        raise ValueError("invalid commander experience")
    experience = int(text)
    commander_rules = numeric_rules.load_commander_progression(transaction)
    resource_rules = numeric_rules.load_recovery_rules(transaction)
    old_position = position(transaction, user_id, commander_rules)
    old_rules = recovery_rules(old_position.level, resource_rules)
    current = _curve(commander_rules).gain(experience, 0)
    client_level_end(current.next_experience)
    transaction.save_commander_experience(user_id, experience)
    rules = recovery_rules(current.level, resource_rules)
    now = server_clock.unix_seconds()
    if old_rules.stamina_max != rules.stamina_max:
        try:
            settled = recovery.update_in_transaction(transaction, user_id, old_rules, now=now)
        except recovery.RecoveryConflict as error:
            raise ValueError(str(error)) from error
        for key in ("stamina", "bp"):
            if key not in changes:
                values[key] = settled[key]
    for key, label, limit in (("stamina", "stamina", rules.stamina_storage_limit),
                              ("bp", "BP", rules.bp_storage_limit)):
        if type(values[key]) is not int or not 0 <= values[key] <= limit:
            raise ValueError(f"invalid {label}")
    previous = transaction.read(user_id)
    stamina_anchor = now if "stamina" in changes else previous[1]
    bp_anchor = now if "bp" in changes else previous[3]
    transaction.update_recovery(user_id, values["stamina"], stamina_anchor, values["bp"], bp_anchor,
                                rules.stamina_max)
