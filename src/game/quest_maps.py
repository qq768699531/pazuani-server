"""v63000 QuestParam definitions and movement over the client's QuestMap."""
import json
import logging
import secrets

import database.character
from database.player import BIG_BOSS_TICKET
from database import activities, gacha as gacha_store, gift_store
from database.core import snapshot_reader
from game import battle_drops, battles, event_boards, friends, gifts, quest_campaign, server_clock, shop_limits, wallet
from game.quest_map_assets import load_map


# ExportedProject/Assets/GameObject/ui_quest.prefab, sprite names chip_<image_no>.
CHIPS = set(range(1, 25)) - {11}
MOVE_FIELDS = ("quest_id map_id old_pos_id_x old_pos_id_y pos_id_x pos_id_y obj_type param1 "
               "set_hp_rate is_symbol_encount is_warp help_user_id help_chara_id help_chara_awake "
               "search_point_id_list friendStepItemIdList friendStepItemNumList").split()


def _fields(row, names):
    return {key: row[key] for key in names.split()}


def _project(source):
    """Only project protocol fields, excluding the captured account's state."""
    raw = source.get("quest", source)
    param = _fields(raw, "quest_id map_id start_pos_id_x start_pos_id_y end_time is_outside_period")
    if "initial_player" in source:
        player = source["initial_player"]
    else:
        player = raw["quest_player"]
        if (any(player.get(key) for key in ("user_name", "user_id", "equip", "model_id", "search_point"))
                or any(player["key_num_array"]) or player["hp_rate"] != 1):
            raise ValueError("initial_player required for an account snapshot")
    param["quest_player"] = _fields(player, "pos_id_x pos_id_y remaining_step_num search_point hp_rate "
                                   "movable_flag_array damage_reduce_rate_array encount_adjust_rate "
                                   "key_num_array auto_recover_rate")
    for field, names in (
            ("quest_map_mass", "mass_type image_no move_flag damage_value ene_encount_rate ene_encount_table_id"),
            ("quest_map_obj", "type map_id pos_id_x pos_id_y param1 param2 param3 param4 param5 name icon_id uid"),
            ("quest_search_point", "search_point_id get_point")):
        if not isinstance(raw[field], list):
            raise ValueError("invalid QuestParam array")
        param[field] = [_fields(row, names) for row in raw[field]]
    # TREASURE_BOX_FRIEND may contain another player's gift and UID.
    param["quest_map_obj"] = [row for row in param["quest_map_obj"] if row["type"] != 1]
    param.update(quest_friend=[], quest_present=[], quest_present_num=0, friend_step_param=[])
    return param


def _integer(value):
    if type(value) is not int or not 0 <= value < 2**31:
        raise ValueError("invalid Quest integer")
    return value


def _position(row, grid, prefix=""):
    x, y = (_integer(row[prefix + "pos_id_" + axis]) for axis in "xy")
    if not 1 <= x <= grid.width or not 1 <= y <= grid.height:
        raise ValueError("Quest position outside map")
    return x, y


def _validate(param, grid):
    _integer(param["quest_id"])
    _integer(param["end_time"])
    if type(param["is_outside_period"]) is not bool:
        raise ValueError("invalid period flag")
    player = param["quest_player"]
    if _position(player, grid) != _position(param, grid, "start_"):
        raise ValueError("initial player must be at the start cell")
    for key in ("remaining_step_num", "search_point", "encount_adjust_rate", "auto_recover_rate"):
        _integer(player[key])
    for name, minimum in (("damage_reduce_rate_array", 2), ("movable_flag_array", 0), ("key_num_array", 5)):
        if not isinstance(player[name], list) or len(player[name]) < minimum:
            raise ValueError("invalid QuestPlayer array")
        for value in player[name]:
            _integer(value)
    if any(rate > 100 for rate in player["damage_reduce_rate_array"]):
        raise ValueError("invalid terrain damage reduction")
    if type(player["hp_rate"]) not in (float, int) or not 0 <= player["hp_rate"] <= 1:
        raise ValueError("invalid QuestPlayer HP")
    masses = {}
    for row in param["quest_map_mass"]:
        kind = _integer(row["mass_type"])
        if kind in masses or _integer(row["image_no"]) not in CHIPS:
            raise ValueError("invalid map mass")
        if type(row["damage_value"]) is not int or not -(2**31) <= row["damage_value"] < 2**31:
            raise ValueError("invalid terrain damage")
        for field in ("move_flag", "ene_encount_rate", "ene_encount_table_id"):
            _integer(row[field])
        masses[kind] = row
    if set(grid.image_numbers) - masses.keys():
        raise ValueError("QuestMapMass does not cover QuestMap")
    for obj in param["quest_map_obj"]:
        if _integer(obj["map_id"]) != param["map_id"] or _integer(obj["type"]) >= 43:
            raise ValueError("invalid QuestMapObj")
        _position(obj, grid)
        if (not isinstance(obj["name"], str) or type(obj["uid"]) is not int or not 0 <= obj["uid"] < 2**64
                or any(type(obj[key]) is not int or not -2**31 <= obj[key] < 2**31
                       for key in ("param1", "param2", "param3", "param4", "param5", "icon_id"))):
            raise ValueError("invalid QuestMapObj fields")
    if sum(row["search_point_id"] == 1 for row in param["quest_search_point"]) != 1:
        raise ValueError("missing or duplicate ONE_STEP")
    for row in param["quest_search_point"]:
        _integer(row["search_point_id"])
        _integer(row["get_point"])
    return masses


def _read(db, map_id, assets):
    path = db.runtime / "quest_v63000.json"
    try:
        if path.is_symlink():
            raise ValueError("linked quest definition")
        if path.exists():
            source = json.loads(path.read_text(encoding="utf-8-sig"))
            param = _project(source)
            # Captured QuestParam files supply map data only. Economy belongs to the course.
            source = {"boards": source.get("boards")}
            grid = load_map(param["map_id"], db.assets)
        else:
            grid = load_map(map_id, db.assets)
            source = quest_campaign.course(grid, map_id)
            param = source["quest"]
        # OneTimeInitQuestMap immediately requests this bundle by map_id.
        if assets is not None and not assets.quest_map_available(param["map_id"]):
            raise LookupError("quest map not published")
        masses = _validate(param, grid)
        if param["end_time"] <= server_clock.unix_seconds():
            param["is_outside_period"] = True
        return source, param, grid, masses
    except (OSError, AttributeError, ValueError, LookupError, TypeError, RecursionError) as exc:
        logging.warning("Quest definition unavailable at %s (%s)", path, type(exc).__name__)
        raise LookupError("QuestParam missing or invalid") from exc


def _prefix(param):
    return f'quest.{param["quest_id"]}.{param["map_id"]}.'


def current(db, tx, user, assets=None):
    return _read(db, tx.value(user, quest_campaign.CURRENT_MAP, 1), assets)


def entry(db, tx, user, config, param, catalog, assets):
    """Preview the destination of QuestInit without changing the current map."""
    prefix = _prefix(param)
    if (config.get("next_map") and not param["is_outside_period"]
            and all(tx.value(user, prefix+"used."+str(uid)) for uid in config["goals"])):
        run = tx.snapshot(user, "board.battle")
        if not run or run["mode"] != "quest" or run["settled"]:
            config, param, _, _ = _read(db, config["next_map"], assets)
    if assets is not None and not assets.portrait_available(event_boards.player(tx, user, catalog)["model_id"]):
        raise LookupError("unpublished quest leader portrait")
    if "quest" in config and not param["is_outside_period"]:
        # Imported maps have geometry only. The bundled route needs a usable
        # random encounter and, until defeated, the guard and its fixed drops.
        enemies = set(config["encounters"].values())
        for obj in param["quest_map_obj"]:
            if obj["type"] in config["symbols"] and not tx.value(user, _prefix(param)+"used."+str(obj["uid"])):
                enemies.add(config["symbols"][obj["type"]])
                battle_drops.material_bonus(tx, config["symbol_material"])
                recruit = config["symbol_recruit"]
                if recruit is not None:
                    enemies.add(recruit)
        if not all(gifts.available(key, catalog.get(key)) for key in enemies):
            raise LookupError("unpublished quest unit")
    return param


# 原包收到 map_id 后才排队加载 (0x70BC94)。预下载只写盘，建图还要求内存中的 TextAsset。
# 首次读取前只查一次队列，资源 GET 成功不能证明冷启动首图可用。
def _init(db, tx, user, config, param, catalog, assets):
    # QuestUserUpdateParam cannot signal a change of bundle. Only switch on QuestInit.
    prefix = _prefix(param)
    param = entry(db, tx, user, config, param, catalog, assets)
    if prefix != _prefix(param):
        carry = tx.value(user, prefix+"remaining_step_num")
        tx.put(user, _prefix(param)+"remaining_step_num", carry + param["quest_player"]["remaining_step_num"])
        tx.put(user, quest_campaign.CURRENT_MAP, param["map_id"])
        tx.put(user, prefix+"joined", 0)
    if not param["is_outside_period"]:
        tx.put(user, "quest.initialized_map", param["map_id"])
    return {key: param[key] for key in ("map_id", "is_outside_period")}


def _matches(data, **fields):
    return all(type(data.get(key)) is type(value) and data[key] == value for key, value in fields.items())


# MyPageQuestTop (0x6103CC) 按地面物品类别计分。对象类型与库存 ID 是两套编号，奖励取自地图。
def _points(tx, user, source, prefix, ids):
    values = {row["search_point_id"]: row["get_point"] for row in source["quest_search_point"]}
    amount = sum(values[i] for i in ids)
    key = prefix + "search_point"
    before = tx.value(user, key, source["quest_player"]["search_point"])
    total = tx.put(user, key, before + amount)
    rewards = []
    interval = source.get("milestone")
    if interval:
        for count in range(before // interval + 1, total // interval + 1):
            rewards.append(dict(search_point=count * interval, reward_name=f'{source["money"]}両'))
        for reward in rewards:
            points = reward["search_point"]
            event_boards.mail_prize(tx, user, (prefix+str(points)).replace(".", "-"), "クエスト探索点報酬",
                                    f'探索点【{points}点】達成報酬#n{reward["reward_name"]}', source["money"])
    return dict(get_search_point=amount, search_point_total_before=before,
                reward_param=rewards, is_reward_get=bool(rewards))


def _state(tx, user, param, prefix):
    player = param["quest_player"]
    for key in ("pos_id_x", "pos_id_y", "remaining_step_num", "search_point"):
        player[key] = tx.value(user, prefix + key, player[key])
    hp_rate = tx.snapshot(user, prefix + "hp_rate")
    if hp_rate is not None:
        player["hp_rate"] = hp_rate
    player["key_num_array"] = [tx.value(user, prefix + f"key.{i}", count)
                               for i, count in enumerate(player["key_num_array"])]
    param["quest_map_obj"] = [obj for obj in param["quest_map_obj"]
                              if not tx.value(user, prefix + "used." + str(obj["uid"]))]
    return player


def _door_request(data):
    fields = ("quest_id", "map_id", "pos_id_x", "pos_id_y", "obj_type",
              "helper_id", "help_chara_id", "help_chara_awake")
    return {key: data[key] for key in fields if key in data}


def _door(tx, user, data, obj, prefix, player, unlocks):
    if not obj or not 7 <= obj["type"] <= 12 or not _matches(data, obj_type=obj["type"]):
        raise LookupError("unknown door")
    index = obj["type"] - 8
    opened = index < 0 or bool(player["key_num_array"][index])
    skill = unlocks.get(obj["type"])
    saved = bool(opened and skill and secrets.randbelow(100) < skill[0])
    response = dict(is_open=opened, is_unlock_skill=saved, unlock_skill_chara_name=skill[1] if saved else "",
                    unlock_skill_name=skill[2] if saved else "")
    if opened:
        if index >= 0 and not saved:
            tx.put(user, prefix + f"key.{index}", player["key_num_array"][index]-1)
        tx.put(user, prefix + "used." + str(obj["uid"]), 1)
        tx.store(user, prefix + "door", dict(x=obj["pos_id_x"], y=obj["pos_id_y"], kind=obj["type"],
                                            request=_door_request(data), response=response))
    return response


def _movable(grid, masses, player, x, y):
    if not (1 <= x <= grid.width and 1 <= y <= grid.height):
        return False
    flag = masses[grid.at(x-1, y-1)]["move_flag"]
    return not flag or flag in player["movable_flag_array"]


def _return_to_start(tx, user, param, grid, masses, prefix, data):
    # MyPageQuestTop 0x60FCE4–0x60FD7C: return from an isolated tile.
    player = param["quest_player"]
    x, y = _position(player, grid)
    start = _position(param, grid, "start_")
    if (not _matches(data, is_warp=True, obj_type=-1, param1=0, is_symbol_encount=False)
            or _position(data, grid, "old_") != (x, y) or _position(data, grid) != start or start == (x, y)
            or not _movable(grid, masses, player, *start)
            or any(_movable(grid, masses, player, *p) for p in ((x-1, y), (x+1, y), (x, y-1), (x, y+1)))):
        raise LookupError("invalid quest return")
    tx.store(user, prefix+"ticket", None)
    tx.store(user, prefix+"door", None)
    tx.put(user, prefix+"pos_id_x", start[0])
    tx.put(user, prefix+"pos_id_y", start[1])
    return dict(is_outside_period=False, is_reward_get=False, reward_param=[])


def _greeting(tx, user, prefix, data, position, ids):
    # CHECK_FRIEND cycles through the configured rewards and skips visited
    # pieces. The client sends parallel JSON strings, not the friend's ID.
    try:
        keys = json.loads(data.get("friendStepItemIdList", "[]"))
        amounts = json.loads(data.get("friendStepItemNumList", "[]"))
    except (TypeError, ValueError, RecursionError) as exc:
        raise LookupError("invalid greeting lists") from exc
    if keys == [] and amounts == []:
        return
    slot = prefix+"greetings"
    shown = tx.snapshot(user, slot) or []
    reward = event_boards.FRIEND_STEP
    pending = [row for row in shown if (row["x"], row["y"]) != position]
    count = len(shown) - len(pending)
    if (not count or not isinstance(keys, list) or not isinstance(amounts, list)
            or len(keys) != count or len(amounts) != count
            or any(type(k) is not int or k != reward["uid"] for k in keys)
            or any(type(n) is not int or n != reward["num"] for n in amounts)):
        raise LookupError("invalid greeting reward")
    tx.store(user, slot, pending or None)
    wallet.change(tx, user, money=count*reward["num"])
    ids.extend([10]*count)


# INetReqQuestUserUpdate 的 17 个业务字段没有步序号。重发窗口限同一预览后的邻格移动，
# 后续来回走到同一坐标是新动作。取消开门和孤立格传送另有分支。
def _move(tx, user, source, param, grid, masses, prefix, data, action):
    player = param["quest_player"]
    x, y = _position(player, grid)
    nx, ny = _position(data, grid)
    if action == "quest_user_update" and (nx, ny) == (x, y):
        # MoveReturn (6.3.0, 0x611C54–0x611E18) reports the cancelled door
        # as the old position. The preview never committed the outward step.
        ox, oy = _position(data, grid, "old_")
        if (abs(ox-x) + abs(oy-y) == 1
                and _matches(data, obj_type=-1, param1=0, is_symbol_encount=False,
                             is_warp=False, search_point_id_list="[]")
                and any(7 <= row["type"] <= 12 and _position(row, grid) == (ox, oy)
                        for row in param["quest_map_obj"])):
            return dict(is_outside_period=False, is_reward_get=False, reward_param=[])
        raise LookupError("invalid quest return")
    if abs(x-nx) + abs(y-ny) != 1 or not _movable(grid, masses, player, nx, ny):
        raise LookupError("invalid quest move")
    obj = next((o for o in param["quest_map_obj"] if _position(o, grid) == (nx, ny)), None)
    kind = obj["type"] if obj else 0
    if action == "quest_open_door":
        # Reconnecting on the guard tile before combat must not bypass the fight.
        if (obj and 8 <= kind <= 12 and _matches(data, obj_type=kind)
                and any(row["type"] in source.get("symbols", {}) for row in param["quest_map_obj"])):
            return dict(is_open=False, is_unlock_skill=False, unlock_skill_chara_name="", unlock_skill_name="")
        return _door(tx, user, data, obj, prefix, player, source["unlocks"])
    steps = player["remaining_step_num"]
    if not steps or _position(data, grid, "old_") != (x, y) or data.get("is_warp"):
        raise LookupError("invalid quest move")
    mass = masses[grid.at(nx-1, ny-1)]
    symbol = kind in source.get("symbols", {})
    if data.get("is_symbol_encount", False) is not symbol:
        raise LookupError("invalid symbol encounter")
    is_key = 13 <= kind <= 17
    pickup = is_key or kind in (1, 18, 19, 20, 21, 22, 23)
    if kind not in (0, 40, 41) and not pickup and not symbol:
        raise LookupError("unsupported quest interaction")
    door = tx.snapshot(user, prefix+"door")
    ids = [1]
    _greeting(tx, user, prefix, data, (nx, ny), ids)
    if door:
        if (door["x"], door["y"]) == (nx, ny):
            ids.append(7)
            if data.get("obj_type") == door["kind"]:
                kind = door["kind"]
        tx.store(user, prefix+"door", None)
    # 6.3.0 reports START_POINT as empty on return (0x611E18). It also
    # rolls the underlying terrain's normal encounter there (0x613E4C).
    if kind == 40 and _matches(data, obj_type=-1, param1=0):
        kind = 0
    if "obj_type" in data and not (_matches(data, obj_type=kind)
            or kind in (40, 41) and _matches(data, obj_type=0)
            or not kind and _matches(data, obj_type=-1, param1=0)):
        raise LookupError("object changed")
    if pickup:
        if is_key:
            index = kind - 13
            tx.put(user, prefix + f"key.{index}", player["key_num_array"][index]+1)
        elif kind == 18:
            tx.add(user, "friend", _integer(obj["param1"]), shop_limits.FRIEND_POINT_LIMIT)
        elif kind == 19:
            wallet.change(tx, user, money=_integer(obj["param1"]))
        elif kind == 20:
            # 0x612120: ReqAnitamaAdd takes param1 from the map object.
            wallet.change(tx, user, anitama=_integer(obj["param1"]))
        elif kind in (21, 22):
            # GetItemText 0x60C480 uses message 928 (不可思議な神符).
            # The map object type and the gacha inventory ID are distinct.
            conn = tx.definition_connection()
            key = BIG_BOSS_TICKET if kind == 21 else gacha_store.UNIT_COSTS["wonder"].item
            props = gift_store.items(conn).get(key)
            held = gift_store.item_balance(conn, user, key)
            if not props or props[0] != key or held and held[1] != props[0]:
                raise LookupError("invalid quest ticket definition")
            total = (held[0] if held else 0) + _integer(obj["param1"])
            gift_store.put_item(conn, user, key, _integer(total), props)
        tx.put(user, prefix+"used."+str(obj["uid"]), 1)
        ids.append(11 if kind == 1 else 5)
    ticket = None
    if symbol or (not kind and mass["ene_encount_rate"] and player["encount_adjust_rate"]):
        table = mass["ene_encount_table_id"]
        char = source["symbols"][kind] if symbol else source["encounters"][table]
        uid = obj["uid"] if symbol else 0
        ticket = dict(quest_id=param["quest_id"], map_id=param["map_id"], char=char, pos_id_x=nx, pos_id_y=ny,
                      points=dict(quest_search_point=param["quest_search_point"],
                                  quest_player=dict(search_point=player["search_point"]),
                                  milestone=source["milestone"], money=source["money"]),
                      obj_type=kind, symbol=symbol, table=table, uid=uid,
                      material=source["symbol_material"] if symbol else None,
                      recruit=source["symbol_recruit"] if symbol else None,
                      hp=tx.value(user, prefix+f"hp.{uid}", battles.BOARD_ENEMY_HP) if symbol else battles.BOARD_ENEMY_HP)
    tx.store(user, prefix+"ticket", ticket)
    tx.put(user, prefix+"pos_id_x", nx)
    tx.put(user, prefix+"pos_id_y", ny)
    tx.put(user, prefix+"remaining_step_num", steps-1)
    # GetNowMapCellDamageValue (0x613A9C) uses chips 8/9 for poison/magma.
    # Apply only negative changes and floor HP at 1% (0x611034–0x611074).
    # 0x612130–0x612148: MEDICINAL_HERBS restores param1 percent.
    herbs = _integer(obj["param1"]) * 100 if kind == 23 else 0
    if mass["damage_value"] < 0 or player["auto_recover_rate"] or herbs:
        image = mass["image_no"]
        reduction = player["damage_reduce_rate_array"][image-8] if image in (8, 9) else 0
        damage = min(0, mass["damage_value"]) * (100 - reduction)
        hp = player["hp_rate"] * 10000
        if damage:
            # DokunumaTask calls AddSearchPoint(DAMAGE_PANEL) at 0x610234.
            ids.append(6)
            hp = max(100, hp + damage)
        tx.store(user, prefix+"hp_rate", min(hp + herbs + player["auto_recover_rate"] * 100, 10000) / 10000)
    rewards = _points(tx, user, source, prefix, ids)
    return dict(is_outside_period=False, is_reward_get=rewards["is_reward_get"], reward_param=rewards["reward_param"])


def encounter(db, tx, user, action, data):
    _, param, _, _ = current(db, tx, user)
    ticket = tx.snapshot(user, _prefix(param)+"ticket")
    symbol = action.endswith("_symbol_encount")
    if (not ticket or param["is_outside_period"] or ticket["symbol"] != symbol
            or not _matches(data, em_quest_id=param["quest_id"])):
        raise LookupError("quest battle unavailable")
    fields = {k: ticket[k] for k in ("map_id", "pos_id_x", "pos_id_y", "obj_type")} if symbol else {
        "ene_encount_table_id": ticket["table"]}
    if not _matches(data, **fields):
        raise LookupError("invalid quest battle position")
    tx.store(user, _prefix(param)+"move", None)
    return ticket


def win(tx, user, run):
    ticket = run["encounter"]
    prefix = _prefix(ticket)
    if tx.snapshot(user, prefix+"ticket") != ticket:
        raise LookupError("expired quest battle")
    if ticket["symbol"]:
        tx.put(user, prefix+"used."+str(ticket["uid"]), 1)
    tx.store(user, prefix+"ticket", None)
    run["quest_result"] = _points(tx, user, ticket["points"], prefix, [8 if ticket["symbol"] else 2])


def _report(tx, user, action, data, param, prefix):
    run = tx.snapshot(user, "board.battle")
    if not run or run["mode"] != "quest":
        raise LookupError("quest battle unavailable")
    ticket = run["encounter"]
    # INetReqQuestUserUpdateForResult has no map_id. After a reconnect it may
    # still acknowledge the last settled battle. Never apply its HP to a new map.
    if (_prefix(ticket) != prefix and (action != "quest_user_update_for_result"
            or ticket["quest_id"] != param["quest_id"] or ticket["map_id"]+1 != param["map_id"])):
        raise LookupError("expired quest battle")
    if action == "quest_user_update_for_result":
        hp = data.get("set_hp_rate")
        if ("quest_result" not in run or type(hp) not in (float, int) or not 0 <= hp <= 1
                or not _matches(data, is_symbol_encount=ticket["symbol"])
                or ticket["symbol"] and not _matches(data, obj_type=ticket["obj_type"])):
            raise LookupError("missing quest victory")
        if not run.get("reported"):
            # GameDirector 0x78CE38 multiplies each fighter's HP by this ratio before truncation.
            tx.store(user, _prefix(ticket)+"hp_rate", float(hp))
            run["reported"] = True
    elif action == "quest_user_update_symbol_encount":
        damage = data.get("damage")
        if (not ticket["symbol"] or type(damage) is not int or not 0 <= damage < 2**63
                or not _matches(data, **{k: ticket[k] for k in ("map_id", "pos_id_x", "pos_id_y", "obj_type")})):
            raise LookupError("wrong symbol")
        if "damage" in run and run["damage"] != damage:
            raise LookupError("conflicting damage")
        if not run["settled"]:
            tx.put(user, prefix+"hp."+str(ticket["uid"]), max(1, ticket["hp"] - damage))
        run["damage"] = damage
    elif action == "quest_user_update_for_lose":
        if ticket["symbol"]:
            raise LookupError("guard exit requires a damage report")
        if run["settled"] and not run.get("lost"):
            raise LookupError("already won")
        if not run["settled"]:
            for axis in "xy":
                tx.put(user, prefix+"pos_id_"+axis, param["start_pos_id_"+axis])
            tx.store(user, prefix+"hp_rate", 1.0)
            tx.store(user, prefix+"ticket", None)
            run.update(settled=True, lost=True)
    tx.store(user, "board.battle", run)
    return run["quest_result"] if action.endswith("_result") else {}


# 原包续战只恢复好友号，可能回传两个零。仅同一探索已验证且资格与队长未变才能沿用。
def _ally(tx, user, action, data, catalog, quest_id):
    # INetReqQuestUserUpdate alone calls this field help_user_id. The other
    # map requests use helper_id. Movement previews carry no skill context.
    if action not in ("quest", "quest_charge", "use_bp_quest", "quest_user_update", "quest_open_door"):
        return None
    key = "help_user_id" if action == "quest_user_update" else "helper_id"
    helper = data.get(key, friends.NO_HELPER)
    if type(helper) is not int or not -1 <= helper < 2**31:
        raise LookupError("invalid quest helper")
    selection = f"quest.{quest_id}.helper"
    reader = snapshot_reader(tx.definition_connection())
    if helper in (friends.NO_HELPER, 0):
        if action == "quest" and activities.Activities(reader).snapshot(user, selection) is not None:
            tx.store(user, selection, None)
        return None
    other = tx.registered_account(helper)
    if not friends.is_helper(tx, user, other):
        raise LookupError("unavailable quest helper")
    # Reciprocal helpers must not acquire each other's equipment locks.
    inventory = database.character.CharacterInventoryTransaction(reader)
    leader = friends.helper_leader(inventory, other, catalog)
    fields = dict(help_chara_id=leader["char_id"], help_chara_awake=leader["awake_param"]["lv"])
    # GameDirector restores _userFriendId from GameSaveData, but not the
    # two fields written by MyPageQuestStart. Accept 0/0 only if this player
    # selected the same eligible friend, leader and awakening before reconnect.
    restored = _matches(data, help_chara_id=0, help_chara_awake=0)
    if not restored and not _matches(data, **fields):
        raise LookupError("quest helper leader changed")
    if action == "quest" or restored:
        borrowed = dict(helper_id=helper, **fields)
        if activities.Activities(reader).snapshot(user, selection) != borrowed:
            if restored:
                raise LookupError("quest helper selection changed")
            tx.store(user, selection, borrowed)
    return leader


def handle(db, tx, user, action, data, catalog, assets=None):
    config, param, grid, masses = current(db, tx, user, assets)
    for field in ("quest_id", "map_id"):
        if field in data and _integer(data[field]) != param[field]:
            raise LookupError("wrong quest map")
    prefix = _prefix(param)
    if action in ("quest_init", "quest"):
        # The caller already holds this player's save lock. Avoid locking
        # absent receipt ranges while both friends refresh their maps.
        view = activities.Activities(snapshot_reader(tx.definition_connection()))
        if view.snapshot(user, prefix+"move") is not None:
            tx.store(user, prefix+"move", None)
    if action == "quest_init":
        # 6.3.0 reports guard damage (even zero) and re-enters the map on
        # both retreat and defeat. A victory has already settled by then.
        # Neither an ordinary encounter nor an unreported fight ends here.
        run = view.snapshot(user, "board.battle")
        if (run and run["mode"] == "quest" and not run["settled"] and "damage" in run
                and _prefix(run["encounter"]) == prefix):
            tx.store(user, prefix+"ticket", None)
            tx.store(user, "board.battle", None)
        return _init(db, tx, user, config, param, catalog, assets)
    # INetReqQuest sends helper details only. An event definition can change
    # during selection, but the client already requested the initialized grid.
    if action == "quest":
        initialized = tx.value(user, "quest.initialized_map")
        if initialized and initialized != param["map_id"]:
            raise LookupError("quest map changed since initialization")
    if param["is_outside_period"] and action != "quest":
        raise LookupError("quest outside period")
    if action == "quest_board":
        boards = config.get("boards")
        board_id = str(_integer(data["board_id"]))
        if not isinstance(boards, dict) or not isinstance(boards.get(board_id), str):
            raise LookupError("missing quest board")
        text = boards[board_id]
        if "board_key" in config:
            # Only the bundled course has a template. Preserve imported board text verbatim.
            index = config["board_key"]
            held = tx.value(user, _prefix(param) + f"key.{index}", param["quest_player"]["key_num_array"][index])
            text = text.format(keys=held)
        return {"text": text}
    if action == "explorer_event_start":
        if not _matches(data, area_id=battles.BOARD_AREAS["quest"]):
            raise LookupError("invalid exploration area")
        tx.put(user, prefix+"entered", server_clock.unix_seconds())
        return {}
    if action in ("quest_user_update_for_result", "quest_user_update_for_lose", "quest_user_update_symbol_encount"):
        if not _matches(data, quest_id=param["quest_id"]):
            raise LookupError("wrong quest id")
        return _report(tx, user, action, data, param, prefix)
    if action == "quest_user_get_present":
        return event_boards.claim_presents(tx, user, "quest", data)
    if action in ("quest", "quest_open_door"):
        door = (view if action == "quest" else tx).snapshot(user, prefix+"door")
        if door and "request" in door:
            # NetworkManager.retryNetRequest resends INetReqQuestOpenDoor before
            # movement. A fresh board already shows the open tile.
            if action == "quest_open_door":
                request = _door_request(data)
                if request.keys() == door["request"].keys() and _matches(request, **door["request"]):
                    return door["response"]
            else:
                del door["request"], door["response"]
                tx.store(user, prefix+"door", door)
    source = dict(config, quest_player=param["quest_player"],
                  quest_search_point=param["quest_search_point"])
    player = _state(tx, user, param, prefix)
    if action == "quest_user_update":
        move = tx.snapshot(user, prefix+"move")
        if move and "request" in move and _matches(data, **move["request"]) and (
                _position(data, grid) == _position(player, grid)):
            return move["response"]
    bonus, source["unlocks"] = 0, {}
    if "quest" in config:
        ally = _ally(tx, user, action, data, catalog, param["quest_id"])
        bonus, source["unlocks"] = quest_campaign.party_bonus(tx, user, catalog, player, ally=ally)
    if action == "quest":
        player.update(event_boards.player(tx, user, catalog))
        if not param["is_outside_period"] and not tx.value(user, prefix+"joined"):
            for key in ("pos_id_x", "pos_id_y", "search_point"):
                tx.put(user, prefix+key, player[key])
            tx.put(user, prefix+"joined", 1)
        param.update(event_boards.social(tx, user, "quest", catalog, prefix))
        # QuestFriendStepParam is indexed from zero at 0x60FF08. Snapshot
        # coordinates, since other players move independently of this view.
        if "quest" not in config:
            # Imported geometry carries no authorized greeting rewards.
            param["quest_friend"] = []
        # MyPageQuestTop.loadStart queues every listed portrait. A friend may
        # have changed leaders since joining. Only visible friends can greet.
        if assets is not None:
            if not assets.portrait_available(player["model_id"]):
                raise LookupError("unpublished quest portrait")
            param["quest_friend"] = [row for row in param["quest_friend"]
                                     if assets.portrait_available(row["model_id"])]
        shown = [dict(x=f["pos_id_x"], y=f["pos_id_y"]) for f in param["quest_friend"]]
        if shown:
            param["friend_step_param"] = [dict(event_boards.FRIEND_STEP)]
        if view.snapshot(user, prefix+"greetings") != (shown or None):
            tx.store(user, prefix+"greetings", shown or None)
        return param
    steps = player["remaining_step_num"]
    if action in ("quest_charge", "use_bp_quest"):
        charge = _integer(config.get("charge", 0))
        if charge <= 0:
            raise LookupError("missing quest charge")
        if action == "quest_charge":
            if not _matches(data, quest_id=param["quest_id"]):
                raise LookupError("unknown quest")
            tx.put(user, prefix+"quote", charge+bonus)
            return dict(base_step=charge, bonus_step=bonus, is_outside_period=False)
        if tx.value(user, prefix+"quote") != charge+bonus:
            raise LookupError("no step request")
        state = battles.spend(tx, user, "bp", 1)
        tx.put(user, prefix+"remaining_step_num", steps+charge+bonus)
        tx.put(user, prefix+"quote", 0)
        return dict(m_bp_rec_all=state["bp_full"], is_outside_period=False)
    if action != "quest_user_add_present" and not _matches(data, quest_id=param["quest_id"], map_id=param["map_id"]):
        raise LookupError("missing quest movement identity")
    run = tx.snapshot(user, "board.battle")
    if run and not run["settled"] and run["mode"] == "quest":
        raise LookupError("finish quest battle first")
    if action == "quest_user_add_present":
        box = next((row for row in param["quest_map_obj"] if row["type"] == 1
                    and _matches(data, obj_uid=row["uid"])), None)
        if not box or not steps or not tx.value(user, prefix+"joined"):
            raise LookupError("no available chest")
        x, y = _position(player, grid)
        nx, ny = _position(box, grid)
        if abs(x-nx) + abs(y-ny) != 1 or not _movable(grid, masses, player, nx, ny):
            raise LookupError("unreachable chest")
        if not _matches(data, quest_id=param["quest_id"], em_item_type=box["param1"], em_id=box["param2"],
                        em_num=box["param3"], em_level=box["param4"], em_awake=box["param5"]):
            raise LookupError("wrong chest contents")
        return event_boards.quest_present(tx, user, data, prefix, box["uid"])
    if action == "quest_user_move":
        if data.get("is_return"):
            tx.store(user, prefix+"move", None)
            return {"remaining_step_num": steps}
        if not steps:
            raise LookupError("no steps left")
        # SelectPlMoveMass requests a preview before updating a single tile.
        preview = dict(preview=True) if data.get("is_return") is False else None
        tx.store(user, prefix+"move", preview)
        return {"remaining_step_num": steps-1}
    if action not in ("quest_user_update", "quest_open_door"):
        raise LookupError("unknown quest action")
    if action == "quest_open_door":
        return _move(tx, user, source, param, grid, masses, prefix, data, action)
    if data.get("is_warp"):
        tx.store(user, prefix+"move", None)
        return _return_to_start(tx, user, param, grid, masses, prefix, data)
    response = _move(tx, user, source, param, grid, masses, prefix, data, action)
    if move:
        receipt = None
        if (move.get("preview") and _position(data, grid) != _position(player, grid)
                and data.get("is_warp") is False and all(key in data for key in MOVE_FIELDS)):
            receipt = dict(request={key: data[key] for key in MOVE_FIELDS}, response=response)
        tx.store(user, prefix+"move", receipt)
    return response
