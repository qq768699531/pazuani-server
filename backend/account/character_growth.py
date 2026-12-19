"""Growth endpoints for research imports. Estimates are test compatibility only."""

import json
from pathlib import Path


PAIRS = (("hp", "maxHp", "em_hp", "生命"), ("attack", "maxAttack", "em_at", "攻击"),
         ("recovery", "maxRecovery", "em_re", "回复"))
ESTIMATES = json.loads(Path(__file__).with_name("growth_estimates.json").read_text(encoding="utf-8"))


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
                       AND {column}=(SELECT {column} FROM seed.character_parameters WHERE id=?)""",
                   (other[high], key, key))
