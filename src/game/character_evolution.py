"""FC2 evolution pairs. Only explicit two-way links to the next star level are playable."""

from collections import Counter
from functools import cache
from itertools import product

from game import character_reference
from game.character_sources import research_data


@cache
def _pairs():
    rows = research_data.fc2

    # A spelling may also be the name of a different star level (No.575/576).
    def labels(row):
        names = {row["name"], row.get("alias"), *row.get("nameOptions", ())}
        return [(name, row.get("stars")) for name in names if name]

    counts = Counter(label for row in rows for label in labels(row))
    known = {label: row for row in rows if row["number"] and not row.get("ambiguous") and "model" in row and "stars" in row
             for label in labels(row) if counts[label] == 1}

    def identities(row):
        names = set(row.get("nameOptions", [row["name"]]))
        # accept the reviewed spelling only on the same FC2 endpoint.
        match = character_reference.records().get(row["model"])
        if (match and character_reference.reviewed(match) and int(match["previous_no"]) == row["number"]
                and match["previous_name"] in names and int(match["Rarity"]) == row["stars"]):
            names.add(match["Japanese"])
        pair = character_reference.shiny_pairs().get(row["model"])
        if pair:
            title, star, _ = character_reference.base_fields(pair[0])
            if (star or 1) == row["stars"]:
                names.add(title + "＋")
        return [(row["number"], row["model"], name, row["stars"]) for name in names]

    pairs = set()
    for row in rows:
        if not row.get("next") or "stars" not in row:
            continue
        target = known.get((row.get("next"), row["stars"] + 1))
        if target and known.get((target.get("previous"), row["stars"])) is row:
            pairs.update(product(identities(row), identities(target)))
    return pairs


def routes(catalog):
    """Resolve IDs in the active server catalog. Never assume an ID from a book number."""
    ids = {(row["collection_no"], row["model_id"], row["name"], row["star_level"]): key
           for key, row in (catalog or {}).items() if key > 0 and not row.get("resource_only")}
    return {ids[a]: ids[b] for a, b in _pairs() if a in ids and b in ids}


def awakening(source, target, level, rules):
    """FC2 覚醒合成. Attribute gains use the server's provisional synthesis rate."""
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
