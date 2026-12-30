"""Catalog projection; visibility never grants ownership or invents identities."""

import copy
from game import character_growth


# [立绘依据](../../docs/COSTUME_EVIDENCE.md) 同名或仅有立绘不能证明独立武将身份。
# got_flag 只取仍持有的实例。find_flag 包含历史发放，出售、合成后也须保留。只下发已发现的公开条目。
AWAKENING_ONLY_MODELS = frozenset({5103})
SPECIAL_ART_START = 300000


def is_artwork_only(character_id, row):
    model = row.get("model_id", row.get("param", {}).get("model_id", 0))
    return character_id >= SPECIAL_ART_START or model >= SPECIAL_ART_START or model in AWAKENING_ONLY_MODELS


def publish(server, catalog):
    """缺图武将保留定义，补齐同模型的立绘和头像后即可公开。"""
    complete = getattr(server.resource_catalog, "complete_models", None)
    projected = {}
    for key, row in catalog.items():
        model = row["model_id"]
        unavailable = is_artwork_only(key, row) or (complete is not None and model not in complete)
        costume = row.get("costume_model_id")
        if costume and (unavailable or complete is not None and costume not in complete):
            row = dict(row, costume_model_id=None)
        if bool(row.get("resource_only")) != unavailable:
            row = dict(row, resource_only=unavailable)
        projected[key] = row
    server.character_catalog = projected
    return projected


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
