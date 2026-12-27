"""Bundled v63000 exploration course. Project placement on the supplied maps."""

from collections import deque
from functools import lru_cache

from database.evolution_materials import BY_NAME
from game import puzzle_rules, server_clock
from game.quest_map_assets import MAP_IDS

CURRENT_MAP = "quest.current_map"
# QuestMapObjType 13–17 (keys), 8–12 (doors) and 29–33 (symbols).
THEMES = (
    ("銅の鍵", 21, "熱血足軽", "炎"), ("銀の鍵", 25, "冷血足軽", "氷"), ("金の鍵", 29, "旋風足軽", "嵐"),
    ("黒の鍵", 33, "勇猛足軽", "聖"), ("虹の鍵", 37, "月夜足軽", "魔"),
)
MATERIALS = ("丸薬", "の枝", "の般若仮面", "の家紋", "の魂", "の印籠", "の神酒")


def party_bonus(tx, user, catalog, player):
    # Project skill presets use em_cnat_ci. Per type, use the strongest active ability.
    values = {108: 0, 112: 0, 113: 0}
    for index, skill, _ in puzzle_rules.party_abilities(tx, user, catalog):
        if index in values:
            values[index] = max(values[index], skill["em_cnat_ci"])
    player["encount_adjust_rate"] = max(0, 100 - values[112])
    player["auto_recover_rate"] = min(100, values[113])
    return values[108]


def _neighbors(x, y):
    return ((x+1, y), (x-1, y), (x, y+1), (x, y-1))


@lru_cache(maxsize=len(MAP_IDS))
def _route(grid, map_id):
    """Place objects along a shortest path over actual terrain, never through a wall."""
    if map_id == 1:
        return (64, 64), (65, 64), (66, 64), (67, 64), (64, 63), (63, 64), (64, 65)
    land = {(i % grid.width + 1, i // grid.width + 1) for i, v in enumerate(grid.tiles) if 50 <= v < 200}
    starts = sorted(p for p in land if all(q in land for q in _neighbors(*p)))
    # Neighboring resource variants reuse much of the terrain. Spread starts across five regions.
    region = (map_id-1) % len(THEMES)
    rank = region * (len(MAP_IDS)//len(THEMES)) + (map_id-1)//len(THEMES) + 1
    pivot = len(starts) * rank // (len(MAP_IDS)+1)
    distance = 5 + (map_id-1) // 10
    for start in starts[pivot:] + starts[:pivot]:
        todo = deque([(start,)])
        seen = {start}
        while todo:
            path = todo.popleft()
            if len(path) == distance + 1:
                gift, board, _ = (p for p in _neighbors(*start) if p != path[1])
                return start, path[1], path[distance//2], path[-2], path[-1], gift, board
            directions = _neighbors(*path[-1])
            first = (map_id-1) % 4
            for pos in directions[first:] + directions[:first]:
                if pos in land and pos not in seen:
                    seen.add(pos)
                    todo.append(path + (pos,))
    raise ValueError("no connected exploration route")


def course(grid, map_id):
    color = (map_id-1) % len(THEMES)
    key_name, char, name, element = THEMES[color]
    material = BY_NAME[element + MATERIALS[((map_id-1) // len(THEMES)) % len(MATERIALS)]][0]
    start, key, gate, money, symbol, gift, board = _route(grid, map_id)
    # Retain distinct base tile families, using only chips present on the original prefab.
    chips = {base + offset: image for image, base in enumerate((50, 80, 110, 140), 1)
             for offset in range(11)}
    chips[200] = 1
    masses = []
    for code in grid.image_numbers:
        image = chips.get(code, code)
        encounter = code == 112 if map_id == 1 else 50 <= code < 200
        masses.append(dict(mass_type=code, image_no=image, move_flag=int(code < 50), damage_value=0,
                           ene_encount_rate=10 if encounter else 0, ene_encount_table_id=int(encounter)))

    def obj(uid, kind, pos, name="", values=(0, 0, 0, 0, 0), icon=0):
        return dict(uid=(map_id-1)*10+uid, type=kind, map_id=map_id, pos_id_x=pos[0], pos_id_y=pos[1],
                    name=name, icon_id=icon, **{f"param{i}": value for i, value in enumerate(values, 1)})

    objects = [
        obj(1, 40, start), obj(2, 13+color, key, key_name, (1, 0, 0, 0, 0)),
        obj(3, 8+color, gate), obj(4, 19, money, "両", (20, 0, 0, 0, 0), 4),
        obj(5, 29+color, symbol, name, (char, 1, 100, 100, 0)),
        obj(6, 1, gift, "両", (0, 0, 20, 0, 0), 4), obj(7, 41, board, values=(map_id, 0, 0, 0, 0)),
    ]
    points = {1: 1, 2: 5, 5: 2, 7: 2, 8: 10, 9: 20, 10: 2, 11: 2}
    player = dict(pos_id_x=start[0], pos_id_y=start[1], hp_rate=1.0, remaining_step_num=5, search_point=0,
                  movable_flag_array=[], damage_reduce_rate_array=[0, 0], key_num_array=[0]*5,
                  encount_adjust_rate=100, auto_recover_rate=0)
    param = dict(quest_id=1, map_id=map_id, start_pos_id_x=start[0], start_pos_id_y=start[1],
                 end_time=server_clock.week_end(), is_outside_period=False, quest_player=player,
                 quest_map_obj=objects, quest_map_mass=masses,
                 quest_search_point=[dict(search_point_id=i, get_point=points.get(i, 1)) for i in range(1, 17)])
    text = (f"{key_name}{key}で扉{gate}を開け、{name}{symbol}を倒そう！"
            + ("#n再入場で次のマップへ。" if map_id < MAP_IDS[-1] else "#n最後のマップです。"))
    goals = tuple(o["uid"] for o in objects if o["type"] in (8+color, 29+color))
    return dict(quest=param, boards={str(map_id): text}, goals=goals,
                next_map=map_id + 1 if map_id < MAP_IDS[-1] else None,
                encounters={1: char}, symbols={29+color: char}, symbol_material=material,
                charge=5, milestone=10, money=20)
