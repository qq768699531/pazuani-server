"""Bundled v63000 exploration course. Project placement on the supplied maps."""
# 原包提供网格，路线是项目推定。选择必经位置时把水面也视为可达，逐个移除钥匙、守卫、门以排除绕路。
# [资料来源](../../docs/SOURCES.md#探索)

from functools import lru_cache

from game.evolution_materials import BY_NAME
from game import event_boards, puzzle_rules, server_clock
from resources.quest_map_assets import MAP_IDS

CURRENT_MAP = "quest.current_map"
POINT_INTERVAL = 10
POINT_MONEY = 20
WATER = 1
WALL = 2
UNLOCK_DOORS = {"アンロック・ブロンズ": (8,), "アンロック・シルバー": (8, 9),
                "アンロック・ゴールド": (8, 9, 10, 11, 12)}
# QuestMapObjType 13–17 (keys), 8–12 (doors) and 29–33 (symbols).
THEMES = (
    ("銅の鍵", 21, "熱血足軽", "炎"), ("銀の鍵", 25, "冷血足軽", "氷"), ("金の鍵", 29, "旋風足軽", "嵐"),
    ("黒の鍵", 33, "勇猛足軽", "聖"), ("虹の鍵", 37, "月夜足軽", "魔"),
)
MATERIALS = ("丸薬", "の枝", "の般若仮面", "の家紋", "の魂", "の印籠", "の神酒")
# Character IDs by map, project placement. #4836 is already in the soul exchange.
GUARD_RECRUITS = {
    1: 8685, 2: 7928, 3: 7630, 4: 8109, 5: 8375,
    6: 8686, 7: 8179, 8: 9486, 9: 7467, 10: 8180,
    11: 8687, 12: 8424, 13: 7631, 14: 9487, 15: 8774,
}


def _abilities(tx, user, catalog, ally):
    yield from puzzle_rules.party_abilities(tx, user, catalog)
    if ally:
        for skill in ally["skill"]:
            yield skill["em_cnattypeid"] - 1, skill, ally["param"]


def boost_pickups(tx, user, catalog, objects, ally):
    # https://forum.gamer.com.tw/C.php?bsn=23829&snA=221 记载目标与档位。
    # 拟定每级加一，玉符兼顾两种，同一物品取最高档。21 是妖魔符。
    targets = {"ブースト・あに玉": (20,), "ブースト・神符": (22,), "ブースト・玉符": (20, 22)}
    bonus = {20: 0, 22: 0}
    for index, skill, _ in _abilities(tx, user, catalog, ally):
        if index != 116:
            continue
        name, _, level = skill["em_cnatname"].partition("LV")
        if level.isdecimal():
            for kind in targets.get(name, ()):
                bonus[kind] = max(bonus[kind], int(level))
    for obj in objects:
        if obj["type"] in bonus and obj["param1"] > 0:
            obj["param1"] = min(2**31 - 1, obj["param1"] + bonus[obj["type"]])


def party_bonus(tx, user, catalog, player, *, ally=None):
    # Retain explicit preset values. For researched labels the level-based
    # rates are project estimates.
    steps = recover = more = less = 0
    unlocks = {}
    for index, skill, param in _abilities(tx, user, catalog, ally):
        if index not in (108, 109, 110, 111, 112, 113, 118):
            continue
        label = skill.get("em_cnatname", "")
        family, _, level = label.partition("LV")
        rank = int(level) if level.isdecimal() else 0
        value = skill["em_cnat_ci"]
        if index == 108:
            steps = max(steps, value)
        elif index == 109:
            player["movable_flag_array"] = [WATER]
        elif index in (110, 111):
            reduction = player["damage_reduce_rate_array"]
            rate = value or rank * 20
            slot = index - 110
            reduction[slot] = max(reduction[slot], min(100, rate))
        elif index == 112:
            rate = value or rank * (20 if family == "エンカウントクローズ" else 10)
            if family == "エンカウントアップ":
                more = max(more, rate)
            else:
                less = max(less, rate)
        elif index == 113:
            recover = max(recover, value)
        elif index == 118 and family in UNLOCK_DOORS:
            doors = UNLOCK_DOORS[family]
            chance = value or rank * (10 if len(doors) == 1 else 15)
            for door in doors:
                if door not in unlocks or chance > unlocks[door][0]:
                    unlocks[door] = (min(chance, 100), param["em_name"], label)
    player["encount_adjust_rate"] = max(0, 100 + more - less)
    player["auto_recover_rate"] = min(100, recover)
    return steps, unlocks


def _neighbors(x, y):
    return ((x+1, y), (x-1, y), (x, y+1), (x, y-1))


# Project placements on the 50 original grids. Each entry gives the start
# and first turn into a narrow path.
EAST, WEST, SOUTH, NORTH = range(4)
_ENTRANCES = (
    (36, 101, NORTH), (35, 88, EAST), (98, 108, NORTH), (114, 51, SOUTH), (114, 55, NORTH),
    (64, 64, WEST), (53, 37, WEST), (51, 67, NORTH), (66, 62, EAST), (69, 34, NORTH),
    (40, 18, NORTH), (45, 47, NORTH), (43, 72, SOUTH), (36, 44, WEST), (80, 23, WEST),
    (32, 44, EAST), (54, 94, SOUTH), (88, 50, NORTH), (88, 49, WEST), (86, 52, SOUTH),
    (80, 95, EAST), (66, 64, EAST), (25, 30, SOUTH), (69, 55, NORTH), (85, 101, WEST),
    (12, 85, WEST), (45, 117, EAST), (63, 122, WEST), (11, 60, NORTH), (13, 57, EAST),
    (18, 57, WEST), (69, 75, SOUTH), (57, 53, SOUTH), (113, 91, EAST), (106, 92, EAST),
    (57, 31, EAST), (31, 68, WEST), (11, 86, NORTH), (38, 13, EAST), (24, 62, NORTH),
    (32, 29, WEST), (17, 36, WEST), (22, 67, EAST), (114, 36, EAST), (67, 26, WEST),
    (115, 100, WEST), (8, 76, NORTH), (115, 18, WEST), (108, 28, EAST), (78, 33, EAST),
)


@lru_cache(maxsize=len(MAP_IDS))
def _route(grid, map_id):
    """Follow the actual corridor so victory reloads the key before the door."""
    def land(pos):
        x, y = pos
        return 1 <= x <= grid.width and 1 <= y <= grid.height and grid.at(x-1, y-1) >= 50

    x, y, turn = _ENTRANCES[map_id-1]
    start = x, y
    adjacent = _neighbors(x, y)
    key = adjacent[turn]
    sides = [p for p in adjacent if p != key and land(p)]
    if not land(start) or not land(key) or len(sides) < 2:
        raise ValueError("invalid quest entrance")
    path = [start, key]
    for _ in range(3):
        onward = [p for p in _neighbors(*path[-1]) if p not in path and land(p)]
        if len(onward) != 1:
            raise ValueError("invalid quest corridor")
        path.append(onward[0])
    return (*path, *sides[:2])


def course(grid, map_id):
    color = (map_id-1) % len(THEMES)
    key_name, char, name, element = THEMES[color]
    material = BY_NAME[element + MATERIALS[((map_id-1) // len(THEMES)) % len(MATERIALS)]][0]
    start, key, symbol, gate, money, gift, board = _route(grid, map_id)
    # Preserve the whole marked corridor. On optional branches, use the
    # original poison and magma chips with project terrain assignments.
    safe = {grid.at(x-1, y-1) for x, y in (start, key, symbol, gate, money, gift, board)}
    # Retain distinct base tile families, using only chips present on the original prefab.
    chips = {base + offset: image for image, base in enumerate((50, 80, 110, 140), 1)
             for offset in range(11)}
    # UI_quest.png: use forests and mountain walls for impassable terrain.
    # Chips 14, 21 and 22 render as solid white, black and cyan in 6.3.0.
    chips.update({14: 3, 21: 23, 22: 24, 200: 1})
    masses = []
    for code in grid.image_numbers:
        image = chips.get(code, code)
        damage = 0
        if code not in safe and code in (57, 87, 117, 147):
            image, damage = 8, -5
        elif code not in safe and code in (58, 88, 118, 148):
            image, damage = 9, -10
        encounter = code in (80, 112) if map_id == 1 else 50 <= code < 200
        flag = WATER if code in (12, 13) else WALL if code < 50 else 0
        masses.append(dict(mass_type=code, image_no=image, move_flag=flag, damage_value=damage,
                           ene_encount_rate=10 if encounter else 0, ene_encount_table_id=int(encounter)))

    def obj(uid, kind, pos, name="", values=(0, 0, 0, 0, 0), icon=0):
        return dict(uid=(map_id-1)*10+uid, type=kind, map_id=map_id, pos_id_x=pos[0], pos_id_y=pos[1],
                    name=name, icon_id=icon, **{f"param{i}": value for i, value in enumerate(values, 1)})

    objects = [
        obj(1, 40, start), obj(2, 13+color, key, key_name, (1, 0, 0, 0, 0)),
        obj(3, 8+color, gate), obj(4, 19, money, "両", (20, 0, 0, 0, 0), 4),
        obj(5, 29+color, symbol, name, (char, 1, 100, 100, 0)),
        obj(6, 1, gift, f"{event_boards.GIFT}両", (0, 0, event_boards.GIFT, 0, 0), 4),
        obj(7, 41, board, values=(map_id, 0, 0, 0, 0)),
    ]
    points = {1: 1, 2: 5, 5: 2, 7: 2, 8: 10, 9: 20, 10: 2, 11: 2}
    player = dict(pos_id_x=start[0], pos_id_y=start[1], hp_rate=1.0, remaining_step_num=5, search_point=0,
                  movable_flag_array=[], damage_reduce_rate_array=[0, 0], key_num_array=[0]*5,
                  encount_adjust_rate=100, auto_recover_rate=0)
    param = dict(quest_id=1, map_id=map_id, start_pos_id_x=start[0], start_pos_id_y=start[1],
                 end_time=server_clock.week_end(), is_outside_period=False, quest_player=player,
                 quest_map_obj=objects, quest_map_mass=masses,
                 quest_search_point=[dict(search_point_id=i, get_point=points.get(i, 1)) for i in range(1, 17)])
    # QuestBoardParam goes directly to the two-line quest_win04_txt label.
    def xy(pos):
        return f"({pos[0]},{pos[1]})"

    goal = "再入場で次へ" if map_id < MAP_IDS[-1] else "全図踏破！"
    text = (f"{key_name}{xy(key)} 所持{{keys}}→{name}{xy(symbol)}\n"
            f"扉{xy(gate)}→両{xy(money)}→{goal}")
    goals = tuple(o["uid"] for o in objects if o["type"] in (8+color, 19, 29+color))
    return dict(quest=param, boards={str(map_id): text}, board_key=color, goals=goals,
                next_map=map_id + 1 if map_id < MAP_IDS[-1] else None,
                encounters={1: char}, symbols={29+color: char}, symbol_material=material,
                symbol_recruit=GUARD_RECRUITS.get(map_id),
                charge=5, milestone=POINT_INTERVAL, money=POINT_MONEY)
