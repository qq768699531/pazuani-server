"""从关卡配置和客户端记录中提取游戏数据。"""

import argparse
import json
from pathlib import Path

from database import campaigns, core


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def campaign_rows(areas):
    rows = []
    for position, area in enumerate(areas):
        row = dict(area)
        key = row.pop("area_id")
        fields = [row.pop(name) for name in campaigns.FIELDS]
        requires = encode(row.pop("requires"))
        enemies = encode(row.pop("enemies"))
        drops = encode(row.pop("drops")) if "drops" in row else None
        if row.keys() - {"no_story", "evening_bonus", "first_clear_item", "capture_percent"}:
            raise ValueError(f"unexpected campaign fields for area {key}")
        rows.append([key, position, *fields, requires, enemies, drops, encode(row)])
    return rows


def store_campaign(conn, areas):
    rows = campaign_rows(areas)
    conn.execute("DELETE FROM normal_campaign")
    if rows:
        markers = ",".join("?" for _ in campaigns.COLUMNS)
        conn.executemany(f"INSERT INTO normal_campaign ({','.join(campaigns.COLUMNS)}) VALUES ({markers})", rows)


def tables():
    areas = json.loads(Path(__file__).with_name("normal_campaign.json").read_bytes())
    return {
        "normal_campaign": {"columns": list(campaigns.COLUMNS), "rows": campaign_rows(areas)},
        "quest_map_override": {"columns": ["id", "map_data", "boards"], "rows": []},
    }


def _fields(row, names):
    return {key: row[key] for key in names.split()}


def project_quest(source):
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


def store_quest(conn, param, boards):
    # 只存初始状态和公告牌，丢弃玩家身份、好友信箱和不属于地图的字段。
    conn.execute("REPLACE INTO quest_map_override (id,map_data,boards) VALUES (1,?,?)",
                 (encode(param), encode(boards)))


def import_schedule(db, kind, source, *, apply=False):
    from game import character_definitions, normal_battles, quest_maps
    from resources.quest_map_assets import load_map

    if kind == "battle":
        normal_battles.validate_schedule(db, source, character_definitions.load(db))
        if apply:
            with core.connect(db) as conn, conn:
                store_campaign(conn, source)
                if campaigns.ordinary(conn) != source:
                    raise ValueError("campaign readback mismatch")
    elif kind == "quest":
        param = project_quest(source)
        quest_maps.validate_map(param, load_map(param["map_id"], db.assets))
        boards = source.get("boards")
        if boards is not None and (not isinstance(boards, dict) or not all(isinstance(v, str) for v in boards.values())):
            raise ValueError("invalid quest boards")
        if apply:
            with core.connect(db) as conn, conn:
                store_quest(conn, param, boards)
                if campaigns.quest_override(conn) != (param, boards):
                    raise ValueError("quest readback mismatch")
    else:
        raise ValueError("unknown campaign")


if __name__ == "__main__":
    from tools.research_db import configured

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("battle", "quest"))
    parser.add_argument("source", type=Path)
    parser.add_argument("--runtime", type=Path, default=Path("runtime"))
    parser.add_argument("--apply", action="store_true", help="校验通过后替换对应配置")
    args = parser.parse_args()
    with configured(args.runtime) as db:
        import_schedule(db, args.kind, json.loads(args.source.read_bytes()), apply=args.apply)
    print(args.kind, "imported" if args.apply else "verified")
