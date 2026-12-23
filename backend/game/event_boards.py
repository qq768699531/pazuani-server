"""Local quest and sugoroku boards. Positions and rewards belong to the save."""
from game import commander_state
from game import friends
from game import quest_maps
from game import numeric_rules
from game import recovery
from game import server_clock
from game import wallet

COINS = {2: 20, 4: 40, 6: 60}
GIFT = 20
SIZE = 8


def number(data, key, default=None):
    value = data.get(key, default)
    if type(value) is not int or not 0 <= value < 2**31:
        raise ValueError("invalid " + key)
    return value


def _bp(tx, user, spend):
    db = tx.definition_connection()
    level = commander_state.position(tx, user, numeric_rules.load_commander_progression(db)).level
    policy = commander_state.recovery_rules(level, numeric_rules.load_recovery_rules(db))
    state = recovery.update_in_transaction(tx, user, policy, resource="bp" if spend else None,
                                           amount=int(spend))
    if not state:
        raise LookupError("missing bp")
    return state["bp_full"]


def _box(tx, user, mode):
    items = [dict(uid=uid, name="両", num=GIFT, friend_name=name, icon_id=4,
                  isMoney=True, received_flag=False) for uid, name in tx.inbox(user, mode)]
    return {mode + "_present": items, mode + "_present_num": len(items)}


def _gift(tx, user, action, mode, data):
    if action.endswith("_get_present"):
        ids = data.get("uid_list", [])
        if not isinstance(ids, list) or len(ids) > 100 or any(
                type(i) is not int or not 0 < i < 2**31 for i in ids):
            raise ValueError("invalid present ids")
        for uid in ids:
            tx.claim(user, mode, uid)
        if ids:
            wallet.change(tx, user, money=GIFT * len(ids))
        return _box(tx, user, mode)
    target = tx.account(number(data, "friend_id"))
    if target not in tx.friends(user):
        raise LookupError("not a friend")
    full = len(tx.inbox(target, mode)) >= 100
    if not full:
        tx.send(user, target, mode, server_clock.unix_seconds() // 86400, friends._name(tx, user))
    return {"is_stock_max": full}


def _player(tx, user, unit):
    return dict(model_id=unit["param"]["model_id"], attribute=unit["param"]["em_attribute"],
                user_name=friends._name(tx, user), equip=unit)


def _dice(tx, user, action, data, view, leader):
    # v63000 drawInit scans positions from 1. Our test board stores zero-based route indices.
    pos = tx.value(user, "pos")
    laps = tx.value(user, "laps")
    moves = tx.value(user, "moves")
    ready = tx.value(user, "dice")
    if action == "use_bp_sugoroku":
        timer = _bp(tx, user, not ready)
        tx.put(user, "dice", 1)
        return {"m_bp_rec_all": timer}
    if action == "sugoroku_user_update":
        new = number(data, "pos_id") - 1
        if not ready or not 0 <= new < SIZE or not 1 <= (new-pos) % SIZE <= 6:
            raise LookupError("invalid roll")
        goal = new < pos
        tx.put(user, "dice", 0)
        tx.put(user, "pos", new)
        tx.add(user, "moves", 1)
        if new in COINS:
            wallet.change(tx, user, money=COINS[new])
        if goal:
            laps = tx.add(user, "laps", 1)
            wallet.change(tx, user, money=100)
        return dict(lap_num=laps, is_goal_reward=goal, goal_reward_name="100両" if goal else "")
    player = _player(tx, user, leader)
    player.update(pos_id=pos + 1, dice_throw_flag=bool(ready), lap_num=laps, move_cnt=moves)
    kinds = [4 if i in COINS else int(i == 0) for i in range(SIZE)]
    path = [dict(index=i, pos_id=i + 1, mass_id=kind, effect_id=kind,
                 effect_param1=COINS.get(i, 0),
                 effect_param2=0, effect_param3=0, effect_param4=0, effect_param5=0,
                 item_num=COINS.get(i, 0), icon_id=0, item_name="両" if i in COINS else "",
                 item_txt="") for i, kind in enumerate(kinds)]
    view.update(_box(tx, user, "sugoroku"), sugoroku_id=1, end_time=server_clock.week_end(), area_id=[1],
                dice_no_table=list(range(1, 7)), start_pos_id=1, yoko_mass_max=SIZE, tate_mass_max=1,
                map_move_rate_x=1.0, map_move_rate_y=1.0, sugoroku_player=player,
                map_param=path, is_outside_period=False, goal_reward_name="100両")
    return view


def handle(db, tx, user, action, data, view, leader):
    if action.startswith("quest") or action == "use_bp_quest":
        identity = _player(tx, user, leader) if action == "quest" else None
        return quest_maps.handle(db, tx, user, action, data, identity)
    mode = "sugoroku"
    if number(data, mode + "_id", 1) != 1 or number(data, "map_id", 1) != 1:
        raise LookupError("unknown board")
    if action.endswith("_present"):
        return _gift(tx, user, action, mode, data)
    return _dice(tx, user, action, data, view, leader)
