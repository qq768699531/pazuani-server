"""Apply an administrative XP edit inside the caller's player transaction."""

import re

from game import commander_state
from game import recovery
from game import server_clock


def edit_progress(transaction, user_id, values, changes):
    text = values["experience"]
    if not isinstance(text, str) or not re.fullmatch(r"0|[1-9][0-9]{0,4095}", text):
        raise ValueError("invalid commander experience")
    experience = int(text)
    commander_rules, resource_rules = transaction.progression_rules()
    old_position = commander_state.position(transaction, user_id, commander_rules)
    old_rules = commander_state.recovery_rules(old_position.level, resource_rules)
    transaction.save_commander_experience(user_id, experience)
    position = commander_state.position(transaction, user_id, commander_rules)
    rules = commander_state.recovery_rules(position.level, resource_rules)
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
    transaction.replace_resources(user_id, values["stamina"], values["bp"],
                                  stamina_anchor, bp_anchor, rules.stamina_max)
