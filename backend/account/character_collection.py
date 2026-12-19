"""Catalog projection; visibility never grants ownership or invents identities."""

import copy


# Test compatibility with paired v63000 artwork. IDs here are file numbers.
COSTUME_OFFSET = 300000


def is_costume(character_id, row):
    return (character_id >= COSTUME_OFFSET or
            row.get("model_id", row.get("param", {}).get("model_id", 0)) >= COSTUME_OFFSET)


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
        if row.get("resource_only") or is_costume(character_id, row):
            continue
        entries.append({
            "param": copy.deepcopy(row["param"]),
            "collection_no": row["collection_no"],
            "got_flag": character_id in owned,
            "find_flag": character_id in discovered,
        })
    entries.sort(key=lambda entry: entry["collection_no"])
    return {"chara_array": entries}


def detail_stock(stock, catalog, resource_paths, character_id):
    if is_costume(character_id, (catalog or {}).get(character_id, {})):
        raise LookupError("costume is not a character")
    if any(item["char_id"] == character_id for item in stock["stock_array"]):
        return stock
    if catalog is None or character_id not in catalog or "param" not in catalog[character_id]:
        raise LookupError("character definition unavailable")
    return {"stock_array": [*stock["stock_array"],
                            {"param": copy.deepcopy(catalog[character_id]["param"])}]}
