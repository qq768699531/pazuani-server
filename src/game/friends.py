"""Friend views and daily helper usage from saved activity."""

from game import character_inventory
from game import commander_state
import database.friends
import database.activities
from game import numeric_rules
from game import preferences
from game import server_clock


def _name(tx, user):
    settings = tx.home_settings(user)
    if not settings or not settings[0]:
        raise LookupError("missing player home name")
    numeric_rules.validate_display_name(settings[0])
    return settings[0]


def my_friends(db, user):
    records = database.friends.my_friend_data(db, user)
    if not records:
        raise LookupError("missing player home settings")
    name = records[0][0]
    numeric_rules.validate_display_name(name)
    rows = []
    for _, other, number, *values in records:
        if other is None:  # The outer join preserves the caller with no friends.
            continue
        if type(number) is not int or not 0 < number < 2**31:
            raise LookupError("missing or invalid public friend ID")
        if any(type(value) is not int or not -(2**31) <= value < 2**31 for value in values):
            raise ValueError("invalid friend preferences")
        rows.append({"id": number, **dict(zip(preferences.REMOTE_FIELDS, values, strict=True))})
    return {"userName": name, "friendList": rows}


def limits(tx, user, rules):
    level = commander_state.position(tx, user, rules).level

    def limit(key):
        growth = rules[key]
        return min(growth["cap"], growth["base"] + growth["per_level"] * (level - 1))

    return level, limit("max_team_cost"), limit("max_friends")


def _summary(tx, user, rules):
    level, cost, capacity = limits(tx, user, rules)
    return {"friend_id": tx.public_id(user), "name": _name(tx, user), "lv": level,
            "last_login": tx.value(user, "login.last"), "pl_maxcost": cost,
            "num_friend": len(tx.friends(user)), "max_friend": capacity}


def _party(db, key, catalog):
    return party_from_equipment(character_inventory.equip_data(db, key, catalog))


def party_from_equipment(data):
    if not data:
        raise LookupError("missing friend formation")
    equip = data["equipData"]
    team = next(t for t in equip["tbl_list"] if t["tbl_id"] == equip["equip_tbl_id"])
    return [unit for unit in team["charaList"] if unit["char_id"] != -1]


def is_helper(tx, user, other):
    return other is not None and other != user and (other in tx.friends(user) or other in tx.builtin_helpers())


def _friend_keys(tx, user, linked, action):
    if action == "friend_pending":
        keys = tx.outgoing(user)
    else:
        keys = list(linked)
        if action == "stock_friend":
            keys.extend(tx.incoming(user))
        elif action == "battle_friend_list":
            keys.extend(key for key in tx.builtin_helpers() if key != user and key not in linked)
    return keys


def _change_friendship(db, tx, user, other, action, linked, rules, full):
    if action in ("delete_friend", "friend_pending_delete"):
        tx.change(user, other, action, server_clock.unix_seconds())
        return {}
    full = full or len(linked) >= _summary(tx, user, rules)["max_friend"]
    ok = other in linked or (not full and tx.change(user, other, action, server_clock.unix_seconds()))
    result = {"result": 0 if ok else 1, "status": ok, "full": full}
    if action == "request_friend":
        result["rem_friend"] = preferences.get(db, other)["rem_friend"]
    return result


def handle(db, user, action, payload, catalog):
    if action == "battle_friend_list" and type(payload.get("big_boss")) is not bool:
        raise ValueError("big_boss must be boolean")
    if action == "invite_code":
        with database.friends.transaction(db) as tx:
            return {"user_id": tx.public_id(user)}
    rules = numeric_rules.load_commander_progression(db)
    with database.activities.transaction(db) as tx:
        linked = tx.friends(user)
        now = server_clock.unix_seconds()
        day, elapsed = divmod(now, 86400)
        if action in ("stock_friend", "battle_friend_list", "friend_pending"):
            keys = _friend_keys(tx, user, linked, action)
            rows = [(key, _summary(tx, key, rules)) for key in keys]
            used = [row["friend_id"] for key, row in rows
                    if (key in linked or action == "battle_friend_list")
                    and tx.value(user, f"help.{row['friend_id']}", -1) == day]
        else:
            field = {"friend_pending_delete": "friend_id", "teaminfo": "tgt_user_id"}.get(action, "tgt_id")
            target = payload.get(field)
            if type(target) is not int or not 0 < target < 2**31:
                raise ValueError("invalid friend ID")
            other = tx.account(target)
            if not other or (other == user and action != "teaminfo"):
                raise LookupError("friend unavailable")
            summary = _summary(tx, other, rules)
            if action == "teaminfo":
                metric = f"raid_points.{now // 604800}"
                score, rank = tx.value(other, metric), tx.rank(other, metric)
            full = summary["num_friend"] >= summary["max_friend"]
            if action in ("approval_friend", "request_friend", "delete_friend", "friend_pending_delete"):
                return _change_friendship(db, tx, user, other, action, linked, rules, full)
            rows = [(other, summary)]

    friends, requests, pending = [], [], []
    for key, row in rows:
        party = _party(db, key, catalog)
        if not party:
            raise LookupError("missing leader")
        if action == "teaminfo":
            return {"user_id": row["friend_id"], "name": row["name"], "rank": rank,
                    "point": score, "equip_array": party, "noEntry": False, "failure": False}
        if action == "check_friend":
            return {"lv": row["lv"], "last_login": row["last_login"], "equip": party[0], "name": row["name"],
                    "full": full, "friend_num": row["num_friend"], "friend_max": row["max_friend"]}
        if action == "friend_pending":
            pending.append({**{k: row[k] for k in ("friend_id", "name", "lv", "last_login")},
                            "leader": party[0]})
            continue
        del row["lv"]
        row.update(approval=int(key in linked), entry_date=linked.get(key, 0), equip=party[0],
                   rem_friend=preferences.get(db, key)["rem_friend"])
        (friends if key in linked else requests).append(row)
    if action == "friend_pending":
        return {"pending_list": pending}
    if action == "battle_friend_list":
        # 066 remains closed. Never advertise points the battle cannot pay out.
        return {"drawList": [{"param": row, "point": 0,
                              "use_timer": 86400-elapsed if busy else 0,
                              "wanderer": not row["approval"], "useCount": int(busy)}
                             for row in friends + requests for busy in [row["friend_id"] in used]]}
    return {"friends": friends, "friend_req": requests, "friendUseList": used}
