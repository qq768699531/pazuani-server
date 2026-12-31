"""拟定常驻猎场。目标来自原技能说明，权重、敌方数值、掉率并非原服记录。"""

import secrets

from game import gifts
from game.evolution_materials import PLUS_MATERIALS


STAGE = 661
# Enemy model, base weight. CCシショウ is an enemy only.
POOLS = {
    66101: ("星たぬきの里", ((1748, 60), (1749, 30), (1750, 10))),
    66102: ("太鼓まつり", ((2881, 60), (2882, 30), (2883, 10))),
    66103: ("ＣＣシショウの修行", ((5071, 20), (5072, 50), (5073, 30))),
    66104: ("梨の国", ((5004, 60), (5005, 30), (5010, 10))),
    66105: ("五色の進化素材＋", ((21, 20), (25, 20), (29, 20), (33, 20), (37, 20))),
    66106: ("妖魔符とあに玉", ((21, 40), (25, 30), (29, 30))),
}
AREAS = frozenset(POOLS)
ELEMENTS = {21: "炎", 25: "氷", 29: "嵐", 33: "聖", 37: "魔"}
# CharaRace.NASHI = 20. 黒猫族未见枚举，单独拟定 21，不能套用全体 ETC。
RACES = {5004: 20, 5005: 20, 5010: 20, 5071: 21}


def choose(area, roll, rates):
    weights = []
    for char, base in POOLS[area][1]:
        delta = rates.get(f"attract{char}", 0) - rates.get(f"avoid{char}", 0)
        if area == 66105:
            delta += rates.get("plus" + ELEMENTS[char], 0)
        weights.append((char, base * max(0, 100 + delta)))
    target = roll * sum(weight for _, weight in weights) // 10000
    for char, weight in weights:
        if target < weight:
            return char
        target -= weight
    raise LookupError("empty hunt pool")


def row(area, catalog, *, rolls=(0, 0, 0), rates=None):
    name, pool = POOLS[area]
    for char, _ in pool:
        source = catalog.get(char)
        if not source or source.get("model_id") != char or not source.get("param"):
            raise LookupError("missing hunt enemy")
        if area <= 66104 and char != 5071 and not gifts.available(char, source):
            raise LookupError("missing hunt reward")
    enemies, drops = [], []
    for wave, roll in enumerate(rolls, 1):
        char = choose(area, roll, rates or {})
        enemies.append(dict(chara_id=char, lv=1, start_turns=3))
        if area == 66105:
            material = PLUS_MATERIALS[ELEMENTS[char] + "の神酒＋"][0]
            drop = dict(material_id=material, chance=25)
        elif char == 5071 or area == 66106:
            kind = "ticket" if area == 66106 and wave == 1 else "orb"
            drop = dict(currency=kind, chance=50 if kind == "ticket" else 25)
        else:
            drop = dict(char_id=char, chance=25)
        drops.append(dict(drop, wave=wave, slot=0))
    return dict(stage_id=STAGE, stage_name="特別な出会い", area_id=area, area_name=name,
                adv_part_id=0, no_story=True, requires=[], area_consumption=10,
                money=500, exp=50, bg_id=1, bgm_id=1, boss_bgm_id=2, game_time=60,
                enemies=enemies, drops=drops)


def rows(catalog):
    result = {}
    for area in POOLS:
        try:
            result[area] = row(area, catalog)
        except LookupError:
            continue  # Independent areas need only their own enemies.
    return result


def encounter(tx, user, area, catalog, rates):
    key = f"battle.rolls.{area}"
    state = tx.snapshot(user, key) or {}
    if "hunt" not in state:
        state["hunt"] = [secrets.randbelow(10000) for _ in range(3)]
        tx.store(user, key, state)
    return row(area, catalog, rolls=state["hunt"], rates=rates)


def balance(param, char, wave):
    hp = 350 * wave
    param.update(em_race=RACES.get(char, 1), em_cnt=3, atk_num=1, em_def=0, em_defrate=0.,
                 em_hpmini=hp, em_hpmax=hp, em_hpnow=hp, em_hprate=0.,
                 em_atmini=50 * wave, em_atmax=50 * wave, em_atrate=0.)
