"""Growth endpoints for research imports. Estimates are provisional only."""

# [数值证据](../../docs/CHARACTER_RESEARCH.md) 中的中间等级只作观测，不能直接作为满级值。

from game.character_growth import PAIRS
from .character_sources import research_data


ESTIMATES = research_data.growth_estimates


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
