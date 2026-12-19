"""FC2 evolution pairs. Only explicit two-way links to the next star level are playable."""

from collections import Counter
from functools import cache
import json
from pathlib import Path


@cache
def _pairs():
    rows = json.loads(Path(__file__).with_name("fc2.json").read_text(encoding="utf-8"))
    names = Counter(label for r in rows for label in (r["name"], r.get("alias")) if label)
    known = {label: r for r in rows if not r.get("ambiguous") and "model" in r and "stars" in r
             for label in (r["name"], r.get("alias")) if label and names[label] == 1}

    def identity(row):
        return row["number"], row["model"], row["name"], row["stars"]

    pairs = {}
    for row in known.values():
        target = known.get(row.get("next"))
        if target and known.get(target.get("previous")) is row and target["stars"] == row["stars"] + 1:
            pairs[identity(row)] = identity(target)
    return pairs


def routes(catalog):
    """Resolve IDs in the active server catalog. Never assume an ID from a book number."""
    ids = {(row["collection_no"], row["model_id"], row["name"], row["star_level"]): key
           for key, row in (catalog or {}).items() if key > 0 and not row.get("resource_only")}
    return {ids[a]: ids[b] for a, b in _pairs().items() if a in ids and b in ids}


def awakening(source, target, level, rules):
    """FC2 覚醒合成. Attribute gains use the server's test-compatible synthesis rate."""
    maximum = rules["awakening_max_level"]
    if type(level) is not int or not 0 <= level <= maximum:
        raise ValueError("invalid evolution awakening")
    stars = source["star_level"]
    if stars <= 4:
        retained = level // 3
    elif stars == 5:
        retained = max(1, level // 2) if level else 0
    elif stars == 6:
        retained = max(1, level * 3 // 4) if level else 0
    else:
        raise ValueError("unsupported evolution")
    awake = dict(target["awake_param"])
    for field in ("hp_up", "atk_up", "rec_up"):
        value = awake[field] + (retained - awake["lv"]) * rules["awakening_attribute_per_level"]
        if not 0 <= value < 2**31:
            raise ValueError("invalid evolution attribute")
        awake[field] = value
    awake.update(lv=retained, lv_max=retained >= maximum)
    return awake
