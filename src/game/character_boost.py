"""全服限时武将攻击加成。"""
# GameDirector.isCharaBoost 按玩法匹配，0x7A2F74 转单精度，0x7A52A4 按 char_id 乘攻击。
# 改基础属性会让客户端重复计算。

import struct

from database import chara_boost as store
from game import server_clock


STAGES = store.STAGES
FIELDS = {"chara_id", "start_date", "end_date", "atk_rate", *STAGES}


def _available(character):
    return (character and not character.get("resource_only")
            and "param" in character and "awake_param" in character)


def validate(rows, catalog):
    if not isinstance(rows, list):
        raise ValueError("武将加成必须为列表")
    periods = {}
    for index, row in enumerate(rows, 1):
        where = f"第 {index} 条武将加成"
        if not isinstance(row, dict) or set(row) != FIELDS:
            raise ValueError(f"{where}字段有误")
        key = row["chara_id"]
        if type(key) is not int or not 0 < key < 2**31 or not _available(catalog.get(key)):
            raise ValueError(f"{where}未指定可用武将")
        start, end = row["start_date"], row["end_date"]
        if type(start) is not int or type(end) is not int or not 0 <= start < end < 2**31:
            raise ValueError(f"{where}时间范围无效")
        rate = row["atk_rate"]
        # GameDirector converts the protocol double to single precision before multiplication.
        if (type(rate) not in (float, int) or not 1 < rate <= 3.4028234663852886e38
                or struct.unpack("f", struct.pack("f", rate))[0] <= 1):
            raise ValueError(f"{where}攻击倍率必须是客户端可表示的大于 1 的数值")
        if any(type(row[k]) is not bool for k in STAGES) or not any(row[k] for k in STAGES):
            raise ValueError(f"{where}至少选择一种适用玩法")
        periods.setdefault(key, []).append((start, end))
    for key, times in periods.items():
        times.sort()
        if any(a[1] > b[0] for a, b in zip(times, times[1:])):
            raise ValueError(f"武将 ID {key} 的加成时间重叠")


def admin_data(server, changes=None):
    catalog = server.character_catalog
    if not catalog:
        raise ValueError("武将定义尚未加载")
    if changes is None:
        rows, revision = store.read(server.db)
    else:
        if not isinstance(changes["expected"], str) or not changes["expected"]:
            raise ValueError("缺少武将加成配置版本")
        validate(changes["rows"], catalog)
        rows, revision = store.save(server.db, changes["rows"], changes["expected"])
    characters = [{"id": key, "name": character["name"]} for key, character in sorted(catalog.items())
                  if key > 0 and _available(character)]
    return dict(rows=rows, revision=revision, characters=characters, now=server_clock.unix_seconds())


def response(db, catalog):
    if not catalog:
        raise ValueError("武将定义尚未加载")
    rows = store.active(db, server_clock.unix_seconds())
    validate(rows, catalog)
    # The remaining CharaBoostData fields do not enable attack multipliers in these modes.
    return {"boost_list": [
        dict(row, awake_stage=False, sugoroku_dice=False, sugoroku_dice_weak=0,
             quest_move=False, quest_encount=False, quest_boss_kill=False,
             quest_poison_damage=False, quest_magma_damage=False, medal=False)
        for row in rows
    ]}
