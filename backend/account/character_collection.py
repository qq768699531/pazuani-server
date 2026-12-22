"""Catalog projection; visibility never grants ownership or invents identities."""

import copy


# paired v63000 artwork. IDs here are file numbers.
COSTUME_OFFSET = 300000


def is_costume(character_id, row):
    return (character_id >= COSTUME_OFFSET or
            row.get("model_id", row.get("param", {}).get("model_id", 0)) >= COSTUME_OFFSET)


def is_public(character_id, row):
    return bool(row) and not row.get("resource_only") and not is_costume(character_id, row)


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
        entries.append({
            "param": copy.deepcopy(row["param"]),
            "collection_no": row["collection_no"],
            "got_flag": character_id in owned,
            "find_flag": character_id in discovered,
        })
    entries.sort(key=lambda entry: entry["collection_no"])
    return {"chara_array": entries}
