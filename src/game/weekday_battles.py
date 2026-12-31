"""Weekday event calendar."""
# FAQ 记载工作日分属性开放。具体难度和发放量按项目配置。
# [资料来源](../../docs/SOURCES.md#战斗与结算)
from datetime import datetime, timezone

from game import counters, server_clock
from game.evolution_materials import BY_NAME

# Each line is one element and three explicit character / reference numbers.
# The normal campaign validator also checks the model at each reference.
SCHEDULE = (("魔", (37, 57, 77)), ("炎", (21, 41, 61)), ("氷", (25, 45, 65)),
            ("嵐", (29, 49, 69)), ("聖", (33, 53, 73)),
            ("", (21, 25, 29)), ("", (21, 25, 29)))
TIERS = (("初級", ("丸薬", "の枝", "の般若仮面")),
         ("中級", ("の般若仮面", "の家紋", "の魂")),
         ("上級", ("の魂", "の印籠", "の神酒")))
STAGES = range(640, 647)
AREAS = frozenset(stage * 100 + i for stage in STAGES for i in range(1, 4))


def today():
    now = server_clock.unix_seconds()
    day = datetime.fromtimestamp(now, timezone.utc).weekday()
    return STAGES[day], (now // 86400 + 1) * 86400


def rows(stage):
    current, end = today()
    if stage != current:
        raise LookupError("weekday battle closed")
    element, lineup = SCHEDULE[stage - STAGES.start]
    name = f"曜日限定合戦　{element}" if element else "一攫千金"
    result = {}
    for tier, (label, materials) in enumerate(TIERS, 1):
        area = stage * 100 + tier
        waves = [dict(chara_id=key, source_no=key, lv=2 * tier, turns=3) for key in lineup]
        drops = []
        if element:
            for index, suffix in enumerate(materials, 1):
                key = BY_NAME[element + suffix][0]
                chance = 5 if suffix == "の神酒" else 75
                drops.append(dict(wave=index, slot=0, material_id=key, chance=chance))
        if tier == 1 and element:
            # FC2 No.22/26 的枝和木为不同素材。追加同属性一波，保留已有掉落。
            waves.append(dict(waves[-1]))
            drops.append(dict(wave=len(waves), slot=0, material_id=BY_NAME[element + "の木"][0], chance=75))
        if tier == 1 and element in ("魔", "聖"):
            # Project acquisition path for the two non-tutorial starter lines.
            waves.append(dict(waves[-1], lv=waves[-1]["lv"] + 1))
            drops.append(dict(wave=len(waves), slot=0, char_id=17 if element == "魔" else 13, chance=33))
        result[area] = dict(stage_id=stage, stage_name=name, area_id=area, area_name=label,
                            adv_part_id=0, no_story=True, requires=[], area_consumption=2 * tier,
                            money=(100 if element else 500) * tier, exp=20 * tier, ends=end,
                            bg_id=1, bgm_id=1, boss_bgm_id=2, game_time=60, enemies=waves, drops=drops)
    return result


def record_clear(tx, user):
    end = server_clock.week_end()
    if tx.value(user, "weekday.cycle") != end:
        counters.put(tx, user, "weekday.cycle", end)
        counters.put(tx, user, "weekday.wins", 0)
    counters.add(tx, user, "weekday.wins", 1, cap=3)
