"""v63000 QuestParam definitions and movement over the client's QuestMap."""
import json
import logging
from pathlib import Path

from game import server_clock
from game.quest_map_assets import load_map


# ExportedProject/Assets/GameObject/ui_quest.prefab, sprite names chip_<image_no>.
CHIPS = set(range(1, 25)) - {11}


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
    if type(player["hp_rate"]) not in (float, int) or not 0 <= player["hp_rate"] <= 1:
        raise ValueError("invalid QuestPlayer HP")
    masses = {}
    for row in param["quest_map_mass"]:
        kind = _integer(row["mass_type"])
        if kind in masses or _integer(row["image_no"]) not in CHIPS:
            raise ValueError("invalid map mass")
        for field in ("move_flag", "damage_value", "ene_encount_rate", "ene_encount_table_id"):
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


def _read(db):
    directory = db.runtime if getattr(db, "mysql", None) else Path(getattr(db, "definitions", db)).parent
    path = directory / "quest_v63000.json"
    try:
        if path.is_symlink():
            raise ValueError("linked quest definition")
        source = json.loads(path.read_text(encoding="utf-8-sig"))
        param = _project(source)
        grid = load_map(param["map_id"], db.assets if getattr(db, "mysql", None) else path.parent)
        masses = _validate(param, grid)
        if param["end_time"] <= server_clock.unix_seconds():
            param["is_outside_period"] = True
        return source, param, grid, masses
    except (OSError, AttributeError, ValueError, LookupError, TypeError, RecursionError) as exc:
        logging.warning("Quest definition unavailable at %s (%s)", path, type(exc).__name__)
        raise LookupError("QuestParam missing or invalid") from exc


def handle(db, tx, user, action, data, identity):
    source, param, grid, masses = _read(db)
    for field in ("quest_id", "map_id"):
        if field in data and _integer(data[field]) != param[field]:
            raise LookupError("wrong quest map")
    if action == "quest_init":
        return {key: param[key] for key in ("map_id", "is_outside_period")}
    if param["is_outside_period"] and action != "quest":
        raise LookupError("quest outside period")
    if action == "quest_board":
        boards = source.get("boards")
        board_id = str(_integer(data["board_id"]))
        if not isinstance(boards, dict) or not isinstance(boards.get(board_id), str):
            raise LookupError("missing quest board")
        return {"text": boards[board_id]}
    player = param["quest_player"]
    prefix = f'quest.{param["quest_id"]}.{param["map_id"]}.'
    for key in ("pos_id_x", "pos_id_y", "remaining_step_num", "search_point"):
        player[key] = tx.value(user, prefix + key, player[key])
    x, y = _position(player, grid)
    if action == "quest":
        player.update(identity)
        return param
    steps = player["remaining_step_num"]
    if action == "quest_user_move":
        if data.get("is_return"):
            return {"remaining_step_num": steps}
        if not steps:
            raise LookupError("no steps left")
        return {"remaining_step_num": steps - 1}
    if action != "quest_user_update" or data.get("is_warp") or data.get("is_symbol_encount"):
        raise LookupError("quest action undefined")
    # MyPageQuestTop.WhiteCellKind has four directions. GetQuestMapCell
    # converts from one-based coordinates to the packed row-major grid.
    try:
        nx, ny = _position(data, grid)
        old = _position(data, grid, "old_")
    except ValueError as exc:
        raise LookupError("invalid quest position") from exc
    if not steps or old != (x, y) or abs(x-nx) + abs(y-ny) != 1:
        raise LookupError("invalid quest move")
    mass = masses[grid.at(nx-1, ny-1)]
    flag = mass["move_flag"]
    if flag and flag not in player["movable_flag_array"]:
        raise LookupError("impassable mass")
    if mass["damage_value"] or mass["ene_encount_rate"] or any(
            _position(obj, grid) == (nx, ny) and obj["type"] not in (0, 40, 41)
            for obj in param["quest_map_obj"]):
        raise LookupError("quest interaction undefined")
    # AddSearchPoint(ONE_STEP) uses the definition, never a client-supplied amount.
    points, = [row["get_point"] for row in param["quest_search_point"] if row["search_point_id"] == 1]
    tx.put(user, prefix + "pos_id_x", nx)
    tx.put(user, prefix + "pos_id_y", ny)
    tx.put(user, prefix + "remaining_step_num", steps-1)
    tx.put(user, prefix + "search_point", player["search_point"] + points)
    return dict(is_outside_period=False, is_reward_get=False, reward_param=[])
