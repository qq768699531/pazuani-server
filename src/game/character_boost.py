"""全服限时武将攻击加成。"""
# GameDirector.isCharaBoost 按玩法匹配，0x7A2F74 转单精度，0x7A52A4 按 char_id 乘攻击。
# 改基础属性会让客户端重复计算。

from database import chara_boost as store
from database.chara_boost import RevisionConflict
from game import server_clock
from game.domain.numeric_rules import single_precision


STAGES = ("normal_stage", "bigboss_stage", "survival_stage", "tough_enemy_stage")
FIELDS = {"chara_id", "start_date", "end_date", "atk_rate", *STAGES}


def available(character):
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
        if type(key) is not int or not 0 < key < 2**31 or not available(catalog.get(key)):
            raise ValueError(f"{where}未指定可用武将")
        start, end = row["start_date"], row["end_date"]
        if type(start) is not int or type(end) is not int or not 0 <= start < end < 2**31:
            raise ValueError(f"{where}时间范围无效")
        rate = row["atk_rate"]
        # GameDirector converts the protocol double to single precision before multiplication.
        if (type(rate) not in (float, int) or not 1 < rate <= 3.4028234663852886e38
                or single_precision(rate) <= 1):
            raise ValueError(f"{where}攻击倍率必须是客户端可表示的大于 1 的数值")
        if any(type(row[k]) is not bool for k in STAGES) or not any(row[k] for k in STAGES):
            raise ValueError(f"{where}至少选择一种适用玩法")
        periods.setdefault(key, []).append((start, end))
    for key, times in periods.items():
        times.sort()
        if any(a[1] > b[0] for a, b in zip(times, times[1:])):
            raise ValueError(f"武将 ID {key} 的加成时间重叠")


def _decode(rows):
    result = []
    for row in rows:
        flags = {stage: getattr(row, stage) for stage in STAGES}
        if any(flag not in (0, 1) for flag in flags.values()):
            raise ValueError("invalid character boost stage")
        result.append(dict(chara_id=row.chara_id, start_date=row.start_date, end_date=row.end_date,
                           atk_rate=row.atk_rate, **{key: bool(value) for key, value in flags.items()}))
    return result


def active(db, catalog):
    if not catalog:
        raise ValueError("武将定义尚未加载")
    rows = _decode(store.active(db, server_clock.unix_seconds()))
    validate(rows, catalog)
    return rows


def configuration(db, catalog, changes=None):
    if not catalog:
        raise ValueError("武将定义尚未加载")
    if changes is None:
        rows, revision = store.read(db)
    else:
        if not isinstance(changes["expected"], str) or not changes["expected"]:
            raise ValueError("缺少武将加成配置版本")
        validate(changes["rows"], catalog)
        rows, revision = store.save(db, changes["rows"], changes["expected"])
    return _decode(rows), revision
