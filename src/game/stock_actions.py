"""Android 6.3.0 character storage and sales."""
# MyPageCharaStorageRoom (0x564E40) 取回时逐项写 uid、chara_id、serial_no。
# 寄存没有相同的 uid 要求。取回时 uid 用于核对，不能代替实例序号。
# [资料来源](../../docs/SOURCES.md#编队与养成)

import json

from game import character_definitions
from game import character_inventory
import database.character
import database.activities
from game import grace, shop_catalog, shop_limits, wallet

STORAGE_LIMIT = 100
# MyPageCharaCostumeListResponse carries a count, not a UserItemType ID.
COSTUME_TICKET = "costume_change_ticket"


def costume_models(row):
    if row.get("resource_only"):
        raise LookupError("unpublished costume")
    models = [row["model_id"]]
    if row.get("costume_model_id"):
        models.append(row["costume_model_id"])
    return models


def _move_character(tx, user, pair, storing):
    if storing and (tx.synthesis_character_in_formation(user, *pair)
                    or pair == (tx.starter_character(user)[0], 0)):
        raise LookupError("protected character")
    tx.move_character(user, *pair, store=storing)


def _sale_price(tx, user, pair, unit):
    if unit.get("favorites"):
        raise character_inventory.FavoriteError("favorite character")
    if (unit.get("grace") or tx.synthesis_character_in_formation(user, *pair)
            or pair == (tx.starter_character(user)[0], 0)):
        raise LookupError("protected character")
    price = unit["param"].get("em_money", 0)
    base = unit["param"]["anitama"]
    per_level = unit["param"]["anitama_awake"]
    level = unit["awake_param"]["lv"]
    if any(type(n) is not int or n < 0 for n in (price, base, per_level, level)):
        raise ValueError("invalid sale price")
    # SellList.CalcSellAnitama (6.3.0 ARM64 0x752324–0x752330).
    return price, base + per_level * level


def _update_flags(tx, user, pair, unit, action, row):
    if action == "update_favorites_user_stock":
        value = row.get("favorites")
        if type(value) is not int or value not in (0, 1):
            raise ValueError("invalid favorite flag")
        unit["favorites"] = value
    else:
        unit["new_flag"] = False
    tx.synthesis_update_character(user, *pair, unit)


def handle(db, user, action, payload, catalog):
    if action == "mypage_chara_storage_room_chara":
        stock = character_inventory.stock(db, user, catalog, stored=True)
        return {"stockCharaList": stock["stock_array"], "limitNum": STORAGE_LIMIT}
    if action in ("chara_costume_list", "exchange_anitama_chara_status"):
        key = payload.get("em_id")
        if type(key) is not int or not catalog or key not in catalog:
            raise ValueError("unknown character")
        if action == "exchange_anitama_chara_status":
            shop_catalog.exchange_character(catalog, key)
            return character_definitions.stock_character(catalog, key, db=db)
        serial = payload.get("serial_no")
        if type(serial) is not int or serial < 0 or catalog[key].get("resource_only") or key in grace.FOX_IDS:
            raise LookupError("unknown costume target")
        with database.character.character_inventory_transaction(db, snapshot=True) as tx:
            unit = tx.synthesis_character(user, key, serial)
            tickets = database.activities.Activities(tx.definition_connection()).value(user, COSTUME_TICKET)
        if not unit:
            raise LookupError("unknown costume target")
        # Only the configured costume is selectable alongside the base model.
        models = costume_models(catalog[key])
        return {"modelIdList": models, "costume_change_id": unit.get("costume_change_id", 0),
                "costume_change_price": 0, "costume_change_ticket": tickets}
    if not isinstance(payload.get("chara_list"), str):
        raise ValueError("expected serialized character list")
    rows = json.loads(payload["chara_list"])
    if not isinstance(rows, list) or not rows:
        raise ValueError("empty character list")
    selling = action == "stock_sell"
    storing = action == "send_chara_storage_room"
    retrieving = action == "return_chara_wating_room"
    stored = retrieving if storing or retrieving or selling else payload.get("isStorageRoom")
    if type(stored) is not bool:
        raise ValueError("invalid storage location")
    seen = set()
    money = gems = 0
    with database.character.character_inventory_transaction(db, write=True, auto_commit=True) as tx:
        if not tx.save_exists(user):
            raise LookupError("save unavailable")
        if storing and tx.storage_size(user) + len(rows) > STORAGE_LIMIT:
            raise LookupError("storage full")
        if retrieving:
            state = database.activities.Activities(tx.definition_connection())
            if tx.character_count(user) + len(rows) > shop_limits.saved_limits(state, user)["storage"]:
                raise LookupError("active stock full")
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("invalid character")
            pair = row.get("chara_id"), row.get("serial_no")
            if any(type(v) is not int or not 0 <= v < 2**31 for v in pair) or pair in seen:
                raise ValueError("invalid character identity")
            seen.add(pair)
            unit = tx.synthesis_character(user, *pair, stored=stored)
            if not unit:
                raise LookupError("unknown character")
            if retrieving or "uid" in row:
                # v63000 waiting-room flag requests use CharaData's default uid (0).
                # ReturnWatingRoom always sends the selected StockChara.uid (0x564E40).
                uid = row.get("uid")
                flag_default = uid == 0 and action in (
                    "update_favorites_user_stock", "update_newflag_user_stock")
                if type(uid) is not int or (not flag_default and uid != unit["param"]["model_id"]):
                    raise LookupError("unknown character")
            if storing or retrieving:
                _move_character(tx, user, pair, storing)
                continue
            if selling:
                price, bonus = _sale_price(tx, user, pair, unit)
                money += price
                gems += bonus
                tx.synthesis_delete_character(user, *pair)
                continue
            _update_flags(tx, user, pair, unit, action, row)
        if selling:
            balance = wallet.change(tx, user, money=money, anitama=gems)
            return {"ryo": money, "new_ryo": balance["money"],
                    "anitama": gems, "new_anitama": balance["anitama"]}
    return {}
