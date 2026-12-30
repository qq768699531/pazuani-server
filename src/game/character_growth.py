"""Growth endpoints for research imports. Estimates are provisional only."""

# [数值证据](../../docs/CHARACTER_RESEARCH.md) 中的中间等级只作观测，不能直接作为满级值。

import struct

from game.character_sources import research_data


PAIRS = (("hp", "maxHp", "em_hp", "生命"), ("attack", "maxAttack", "em_at", "攻击"),
         ("recovery", "maxRecovery", "em_re", "回复"))
ESTIMATES = research_data.growth_estimates


def _single(number):
    return struct.unpack("<f", struct.pack("<f", number))[0]


def player_rates(source):
    """StockChara.getHp/getAt/getRe (6.3.0 ARM64, 0x6D7280–0x6D739C)."""
    steps = source["em_maxlv"] - 1
    deltas = {prefix + "rate": source[prefix + "max"] - source[prefix + "mini"]
              for _, _, prefix, _ in PAIRS}
    if not steps or not any(deltas.values()):
        return {}
    rates = {}
    for key, delta in deltas.items():
        if source[key] != 1.0:  # Explicit configuration overrides the template.
            rates[key] = source[key]
            continue
        rate = _single(delta / steps)
        # The client truncates a single-precision product. Step up one float
        # only if the rounded rate would miss the configured maximum.
        if _single(rate * steps) < delta:
            bits, = struct.unpack("<I", struct.pack("<f", rate))
            rate, = struct.unpack("<f", struct.pack("<I", bits + 1))
        rates[key] = rate
    return rates


def validate(param):
    for _, _, prefix, label in PAIRS:
        low, high = param[prefix + "mini"], param[prefix + "max"]
        if low < 0 or high < low:
            raise ValueError(f"武将 {param['em_id']} 的{label}须满足 0 ≤ 初始值 ≤ 最大值")


def with_estimates(row):
    # Real endpoints always take priority. Keep estimates out of the source records.
    estimate = ESTIMATES.get(str(row.get("model")))
    if estimate and estimate["name"] in (row["name"], row.get("alias")):
        return {**estimate["values"], **row}
    return row


def complete_maxima(db, key, model, row, wiki):
    """Join a partial Lv1 report to the same form before final catalog validation."""
    other = wiki.get(model)
    if not other or row["name"] not in (other["name"], other.get("alias")) or "hp" not in row:
        return
    if row.get("maxLevel") and other.get("maxLevel") and row["maxLevel"] != other["maxLevel"]:
        return
    other = with_estimates(other)
    for low, high, prefix, _ in PAIRS:
        if high in row or high not in other or low not in row or row[low] != other.get(low):
            continue
        column = prefix + "max"
        db.execute(f"""UPDATE character_parameters SET {column}=? WHERE id=?
                       AND {column}=(SELECT {column} FROM seed_character_parameters WHERE id=?)""",
                   (other[high], key, key))
