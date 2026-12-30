"""Catalog projection; visibility never grants ownership or invents identities."""

import copy
from game import character_growth


# Resource-only rows include unresolved artwork. See docs/COSTUME_EVIDENCE.md.
AWAKENING_ONLY_MODELS = frozenset({5103})
SPECIAL_ART_START = 300000


def is_artwork_only(character_id, row):
    model = row.get("model_id", row.get("param", {}).get("model_id", 0))
    return character_id >= SPECIAL_ART_START or model >= SPECIAL_ART_START or model in AWAKENING_ONLY_MODELS


def is_public(character_id, row):
    return bool(row) and not row.get("resource_only") and not is_artwork_only(character_id, row)


def has_description(row):
    # MyPageCharaStatusDetailTask (0x668ED0) can enable the button directly
    # from CharacterParamResponse, without a separate request_chara_status.
    text = row.get("description")
    return row["param"].get("has_description") is True and isinstance(text, str) and bool(text.strip())


def from_stock(stock, catalog=None, resource_paths=(), *, acquired=()):
    owned = {character["char_id"] for character in stock["stock_array"]}
    return from_ids(owned, acquired, catalog)


def from_ids(owned, acquired, catalog):
    if catalog is None:
        raise LookupError("character catalog unavailable")
    if owned - catalog.keys():
        raise LookupError("owned character definition unavailable")
    # Current ownership and historical discovery are separate protocol states.
    discovered = owned | set(acquired)
    entries = []
    for character_id in discovered & catalog.keys():
        row = catalog[character_id]
        if "param" not in row or "collection_no" not in row:
            raise LookupError("complete character definition unavailable")
        if not is_public(character_id, row):
            continue
        param = copy.deepcopy(row["param"])
        if "has_description" in param:
            param["has_description"] = has_description(row)
        if "em_maxlv" in param:  # Identity-only entries have no growth fields.
            param.update(character_growth.player_rates(param))
        entries.append({
            "param": param,
            "collection_no": row["collection_no"],
            "got_flag": character_id in owned,
            "find_flag": character_id in discovered,
        })
    entries.sort(key=lambda entry: entry["collection_no"])
    return {"chara_array": entries}
