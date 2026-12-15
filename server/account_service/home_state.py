"""Persisted home fields; unavailable fields are not synthesized here."""

import commander_state
import database
import recovery


MAX_INT = 2 ** 31 - 1


def project(db, user_id, commander_rules, resource_rules, *, now=None):
    with database.commander_transaction(db) as transaction:
        if transaction.commander_experience(user_id) is None:
            return None
        progress = commander_state.position(transaction, user_id, commander_rules)
        balance = transaction.wallet_balance(user_id)
        if balance is None:
            raise LookupError("persisted wallet unavailable")
        rules = commander_state.recovery_rules(progress.level, resource_rules)
        user = {"lv": progress.level, "exp": progress.experience,
                "ryo": balance[0], "anitama": balance[1], "bp_max": rules.bp_max}
        level = {"pl_beforexp": progress.before_experience,
                 "pl_nextexp": progress.next_experience,
                 "pl_maxconsumption": rules.stamina_max}
        for field, key in (("pl_maxcost", "max_team_cost"), ("pl_maxfriend", "max_friends")):
            growth = commander_rules[key]
            level[field] = min(growth["cap"], growth["base"] + growth["per_level"] * (progress.level - 1))
        if any(type(value) is not int or not 0 <= value <= MAX_INT
               for value in (*user.values(), *level.values())):
            raise OverflowError("home progress exceeds client integer range")
        result = {"user_status": user, "lv_status": level}
        if transaction.read(user_id) is not None:
            resources = recovery.update_in_transaction(transaction, user_id, rules, now=now)
            if resources is None:
                raise LookupError("recovery state unavailable for current tutorial state")
            user.update({
                "stamina": resources["stamina"], "bp": resources["bp"],
                "stm_need_sec": resources["stamina_next"] or rules.stamina_interval,
                "bp_need_sec": resources["bp_next"] or rules.bp_interval,
            })
            result.update({"rec_stm_h": 3600 // rules.stamina_interval,
                           "rec_bp_h": 3600 // rules.bp_interval})
        return result
