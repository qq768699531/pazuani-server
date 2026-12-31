"""Famitsu's 2013 two-tier ねこ大発生."""
# 法米通 2013 年报道可核对活动分档。敌人参数和掉落权重是项目配置。
# [资料来源](../../docs/SOURCES.md#战斗与结算)

from game import battle_drops, gifts, server_clock
from game.domain import training_cats


STAGE = 660
AREAS = (66001, 66002)
# (character, HP, attack, initial countdown) in the last wave of each tier.
_FINALS = (
    ((426, 12873, 251, 4), (425, 4873, 171, 3)),
    ((424, 51391, 580, 4), (426, 15955, 640, 3), (425, 5955, 390, 2)),
)


def deadline(catalog):
    # One hour daily. The exact time is provisional (20:00 JST).
    now = server_clock.unix_seconds()
    remaining = 12 * 3600 - now % 86400
    if not 0 < remaining <= 3600 or not catalog:
        return None
    for key in {enemy[0] for tier in _FINALS for enemy in tier}:
        model, book, star, _ = training_cats.PROFILES[key]
        unit = catalog.get(key)
        if (not gifts.available(key, unit)
                or (unit["model_id"], unit["collection_no"], unit.get("star_id")) != (model, book, star)
                or training_cats.base_experience(key, unit["param"]) is None):
            return None
    return now + remaining


def _enemy(key, hp, attack, countdown):
    return dict(chara_id=key, source_no=training_cats.PROFILES[key][1], lv=1,
                hp=hp, attack=attack, start_turns=countdown, turns=2)


def rows(catalog):
    end = deadline(catalog)
    if end is None:
        raise LookupError("closed cat battle")
    result = {}
    for area, name, cost, final in zip(AREAS, ("銀ねこ", "金ねこ"), (10, 20), _FINALS):
        # Earlier waves and drop odds are inferred. Each wave can yield one
        # daruma for the leader, including the last wave with multiple enemies.
        escorts = final[1:][::-1]
        waves = [_enemy(*escorts[i % len(escorts)]) for i in range(4)]
        waves.append(dict(_enemy(*final[0]), companions=[_enemy(*e) for e in final[1:]]))
        row = dict(stage_id=STAGE, stage_name="怪奇！ねこ大発生！", adv_part_id=0, no_story=True,
                   area_id=area, area_name=name, requires=[], area_consumption=cost, ends=end,
                   money=cost ** 2 * 20, exp=cost ** 2 * 4, bg_id=1, bgm_id=1, boss_bgm_id=2,
                   game_time=60, enemies=waves,
                   drops=[dict(wave=i, slot=0, char_id=enemy["chara_id"], chance=50)
                          for i, enemy in enumerate(waves, 1)])
        battle_drops.validate(row, catalog)
        result[area] = row
    return result
