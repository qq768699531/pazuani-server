"""v63000 Grace Road."""
# 加护之道战后选择效果，与消耗同形态武将开槽、消耗狐狸安装宝珠是三个独立入口。
# [资料来源](../../docs/SOURCES.md#编队与养成)
import secrets

from database.character import CharacterInventoryTransaction
from game import battle_drops, grace, server_clock


STAGE = 650
FLOWER_STAGE, FLOWER_AREA, GOLD_KEY = 651, 65101, 27
_DURATION = 30
_TIMER = "flower.until"
TIERS = (("初級", 4039, 1), ("中級", 4039, 4), ("上級", 4040, 7), ("超級", 4041, 10))
REGULAR = range(STAGE * 100 + 1, STAGE * 100 + len(TIERS) + 1)
AREAS = frozenset((*REGULAR, FLOWER_AREA))


def info(stages):
    if stages and stages[0]["mode_grace"]:
        return server_clock.weekly_banner(stages[0]["cam_end_date"])
    return None


def rows(catalog):
    from game import normal_battles

    result = {}
    try:
        for tier, (label, fox, _) in enumerate(TIERS, 1):
            area = REGULAR[tier - 1]
            if catalog[fox]["model_id"] != 8529 + grace.FOX_IDS.index(fox):
                raise LookupError("invalid orb carrier")
            waves = [dict(chara_id=key, source_no=key, lv=2 * tier, turns=3)
                     for key in (21, 25, 29, 33, 37)[:tier + 1]]
            for enemy in waves:
                normal_battles._enemy_param(enemy, catalog)
            row = dict(stage_id=STAGE, stage_name="加護の道", area_id=area, area_name=label,
                       no_story=True, adv_part_id=0, requires=[area - 1] if tier > 1 else [],
                       area_consumption=tier * 2, exp=tier * 20, money=tier * 100, enemies=waves,
                       bg_id=1, bgm_id=1, boss_bgm_id=2, game_time=60,
                       drops=[dict(wave=len(waves), slot=0, char_id=fox, chance=20)])
            battle_drops.validate(row, catalog)
            result[area] = row
    except (KeyError, TypeError, ValueError) as exc:
        raise LookupError("missing grace battle data") from exc
    return result


def flower_row(catalog):
    final = rows(catalog)[REGULAR[-1]]
    return dict(final, stage_id=FLOWER_STAGE, stage_name="加護の花道", area_id=FLOWER_AREA,
                requires=[], drops=[dict(final["drops"][0], chance=50)])


def flower_open(tx, user):
    return tx.value(user, _TIMER) > server_clock.unix_seconds()


def flower_stage(tx, user, catalog):
    from game import normal_battles

    stage, = normal_battles.listing(tx, user, {FLOWER_AREA: flower_row(catalog)})
    if flower_open(tx, user):
        stage.update(cam_end_date=tx.value(user, _TIMER))
    else:
        stage.update(used_key_type=3, used_key_num=1, minute_limit=_DURATION)
    return stage


def unlock(tx, user, catalog):
    flower_row(catalog)
    if not flower_open(tx, user):
        if not tx.item_count(user, GOLD_KEY):
            return dict(iResultNo=1)
        if tx.consume(user, GOLD_KEY, 1) != GOLD_KEY:
            raise LookupError("incorrect gold key")
        tx.put(user, _TIMER, server_clock.unix_seconds() + _DURATION * 60)
    return dict(iResultNo=0)


def flower_battle(tx, user, catalog):
    if not flower_open(tx, user):
        raise LookupError("gold key required")
    return dict(flower_row(catalog), ends=tx.value(user, _TIMER))


def _roll(area):
    if area == FLOWER_AREA:
        rank = 11 + secrets.randbelow(2) if secrets.randbelow(5) == 0 else 10
    else:
        rank = min(10, TIERS[area - REGULAR.start][2] + secrets.randbelow(3))
    return grace.roll_ability(1 + secrets.randbelow(5), rank)


def settle(tx, user, run, units):
    # Only paid victories roll orbs. Neither preview nor resume exposes a choice.
    area = run["area"]
    inv = CharacterInventoryTransaction(tx.definition_connection())
    for fox in units:
        char, serial = fox["char_id"], fox["serial_no"]
        if char != (4041 if area == FLOWER_AREA else TIERS[area - REGULAR.start][1]):
            raise LookupError("invalid orb drop")
        owned = inv.synthesis_character(user, char, serial)
        owned.update(grace_num=1, grace=[_roll(area)])
        inv.synthesis_update_character(user, char, serial, owned)
        fox.update(grace_num=1, grace=owned["grace"])
        fox["param"]["em_grace_max"] = 1
    target = run["lineup"][0][1:3]
    chance = run["skill_rates"].get("grace", 10000) // 2
    choices = []
    if target[0] not in grace.FOX_IDS and secrets.randbelow(10000) < chance:
        choices.append(_roll(area))
    return grace.offer(tx, user, *target, choices)
