"""Persisted commander XP with provisional, configuration-driven progression."""

import numeric_rules
import player_progress
import recovery


def _curve(rules):
    return player_progress.CommanderExperienceCurve(**rules["experience_formula"])


def position(transaction, user_id, rules):
    experience = transaction.commander_experience(user_id)
    if experience is None:
        raise LookupError("commander experience unavailable")
    return _curve(rules).gain(experience, 0)


def recovery_rules(level, rules):
    return recovery.Rules(
        numeric_rules.stamina_cap_for_commander_level(level, rules),
        rules["stamina_seconds_per_point"], rules["bp_cap"], rules["bp_seconds_per_point"])


def award_in_transaction(transaction, user_id, amount, commander_rules, resource_rules, *, now=None):
    """Call within the same transaction as the reward and its idempotency record."""
    previous = position(transaction, user_id, commander_rules)
    current = _curve(commander_rules).gain(previous.experience, amount)
    old_rules = recovery_rules(previous.level, resource_rules)
    new_rules = recovery_rules(current.level, resource_rules)
    if old_rules.stamina_max != new_rules.stamina_max and transaction.read(user_id) is not None:
        recovery.increase_stamina_limit_in_transaction(
            transaction, user_id, old_rules, new_rules, now=now)
    transaction.save_commander_experience(user_id, current.experience)
    return current
