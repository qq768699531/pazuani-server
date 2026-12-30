"""武将成长上下限校验和客户端单精度成长率。"""

import struct


PAIRS = (("hp", "maxHp", "em_hp", "生命"), ("attack", "maxAttack", "em_at", "攻击"),
         ("recovery", "maxRecovery", "em_re", "回复"))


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
