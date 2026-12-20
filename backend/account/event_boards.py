"""Local quest and sugoroku boards. Positions and rewards belong to the save."""
import commander_state
import friends
import puzzle_rules
import numeric_rules
import recovery
import server_clock
import wallet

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
    if mode == "quest":
        for row in items:
            row["is_from_tresure_box"] = False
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
    field = "send_user_id" if mode == "quest" else "friend_id"
    target = tx.account(number(data, field))
    if target not in tx.friends(user):
        raise LookupError("not a friend")
    full = len(tx.inbox(target, mode)) >= 100
    sent = not full and tx.send(user, target, mode, server_clock.unix_seconds() // 86400,
                                friends._name(tx, user))
    result = {"is_stock_max": full}
    if mode == "quest":
        result.update(_box(tx, user, mode), is_not_add=not sent)
    return result


def _player(tx, user, unit):
    return dict(model_id=unit["param"]["model_id"], attribute=unit["param"]["em_attribute"],
                user_name=friends._name(tx, user), equip=unit)


def _quest(tx, user, action, data, view, leader, catalog):
    abilities = puzzle_rules.quest_abilities(tx, user, catalog)
    steps = tx.value(user, "steps", 6)
    x, y = tx.value(user, "x"), tx.value(user, "y")
    points = tx.value(user, "search")
    opened = tx.value(user, "door")
    if action == "quest_init":
        return dict(map_id=1, is_outside_period=False)
    if action == "quest_board":
        return {"text": f"探索ポイント {points}　残り {steps} 歩。5ポイントごとに50両！"}
    if action == "use_bp_quest":
        timer = _bp(tx, user, not steps)
        if not steps:
            tx.put(user, "steps", 6 + abilities["steps"])
        return dict(m_bp_rec_all=timer, is_outside_period=False)
    if action == "quest_charge":
        return dict(base_step=min(steps, 6), bonus_step=max(0, steps - 6), is_outside_period=False)
    if action == "quest_user_move":
        # Preview only. The position update is the commit point for a move.
        return dict(remaining_step_num=max(0, steps - int(not data.get("is_return"))))
    if action == "quest_open_door":
        door = number(data, "pos_id_x"), number(data, "pos_id_y")
        if door != (2, 0) or number(data, "obj_type") != 7 or abs(x-2) + y != 1:
            raise LookupError("invalid door")
        tx.put(user, "door", 1)
        view["is_open"] = True
        if "unlock" in abilities:
            view["is_unlock_skill"] = True
            view["unlock_skill_chara_name"], view["unlock_skill_name"] = abilities["unlock"]
        return view
    if action == "quest_user_update":
        old = number(data, "old_pos_id_x"), number(data, "old_pos_id_y")
        nx, ny = number(data, "pos_id_x"), number(data, "pos_id_y")
        if (not steps or old != (x, y) or max(nx, ny) >= SIZE or abs(x-nx) + abs(y-ny) != 1
                or ((nx, ny) == (2, 0) and not opened)):
            raise LookupError("invalid move")
        tx.put(user, "x", nx)
        tx.put(user, "y", ny)
        tx.put(user, "steps", steps - 1)
        total = tx.add(user, "search", 1)
        earned = total % 5 == 0
        if earned:
            wallet.change(tx, user, money=50)
        return dict(is_outside_period=False, is_reward_get=earned,
                    reward_param=[dict(reward_name="50両", search_point=total)] if earned else [])
    player = _player(tx, user, leader)
    player.update(pos_id_x=x, pos_id_y=y, search_point=points, remaining_step_num=steps,
                  hp_rate=1.0, movable_flag_array=[1]*10, damage_reduce_rate_array=abilities["reduce"],
                  encount_adjust_rate=abilities["encounter"], key_num_array=[0]*5,
                  auto_recover_rate=abilities["recover"])
    objects = [dict(type=kind, map_id=1, pos_id_x=pos, pos_id_y=0, param1=1, param2=0,
                    param3=0, param4=0, param5=0, name=name, icon_id=0, uid=pos+1)
               for pos, kind, name in [(0, 40, "出発"), (1, 41, "案内"), (2, 7, "木の扉")]
               if kind != 7 or not opened]
    view.update(_box(tx, user, "quest"), quest_id=1, map_id=1, end_time=server_clock.week_end(),
                quest_player=player, quest_map_obj=objects, is_outside_period=False,
                quest_map_mass=[dict(mass_type=i, image_no=i, move_flag=1, damage_value=0,
                                     ene_encount_rate=0, ene_encount_table_id=0) for i in range(10)],
                quest_search_point=[dict(search_point_id=i, get_point=int(i == 1)) for i in range(1, 17)])
    return view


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


def handle(tx, user, action, data, view, leader, catalog):
    mode = "quest" if "quest" in action else "sugoroku"
    if number(data, mode + "_id", 1) != 1 or number(data, "map_id", 1) != 1:
        raise LookupError("unknown board")
    if action.endswith("_present"):
        return _gift(tx, user, action, mode, data)
    if mode == "quest":
        return _quest(tx, user, action, data, view, leader, catalog)
    return _dice(tx, user, action, data, view, leader)
