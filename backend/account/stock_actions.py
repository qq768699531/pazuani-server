"""Local character storage actions. Prices come only from persisted character data."""

import json

import character_definitions
import character_inventory
import database.character
import wallet

STORAGE_LIMIT = 100


def handle(db, user, action, payload, catalog):
    if action == "mypage_chara_storage_room_chara":
        stock = character_inventory.stock(db, user, catalog, stored=True)
        return {"stockCharaList": stock["stock_array"], "limitNum": STORAGE_LIMIT}
    if action == "exchange_anitama":
        balance = wallet.balance(db, user)
        if balance is None:
            raise LookupError("wallet unavailable")
        return {"m_exchange_list": [], "m_user_anitama": balance["anitama"]}
    if action in ("chara_costume_list", "exchange_anitama_chara_status"):
        key = payload.get("em_id")
        if type(key) is not int or not catalog or key not in catalog:
            raise ValueError("unknown character")
        if action == "exchange_anitama_chara_status":
            return character_definitions.stock_character(catalog, key, db=db)
        return {"modelIdList": [catalog[key]["model_id"]], "costume_change_id": 0,
                "costume_change_price": 0, "costume_change_ticket": 0}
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
        if storing and tx.storage_size(user) + len(rows) > STORAGE_LIMIT:
            raise LookupError("storage full")
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("invalid character")
            pair = row.get("chara_id"), row.get("serial_no")
            if any(type(v) is not int or not 0 <= v < 2**31 for v in pair) or pair in seen:
                raise ValueError("invalid character identity")
            seen.add(pair)
            unit = tx.synthesis_character(user, *pair, stored=stored)
            if not unit or ("uid" in row and (type(row["uid"]) is not int or
                                              row["uid"] != unit.get("uid", pair[1]))):
                raise LookupError("unknown character")
            if storing or retrieving:
                if storing and (tx.synthesis_character_in_formation(user, *pair)
                                or pair == (tx.starter_character(user)[0], 0)):
                    raise LookupError("protected character")
                tx.move_character(user, *pair, store=storing)
                continue
            if selling:
                if (unit.get("favorites") or unit.get("grace") or tx.synthesis_character_in_formation(user, *pair)
                        or pair == (tx.starter_character(user)[0], 0)):
                    raise LookupError("protected character")
                price = unit["param"].get("em_money", 0)
                bonus = unit["param"].get("anitama", 0)
                if any(type(n) is not int or n < 0 for n in (price, bonus)):
                    raise ValueError("invalid sale price")
                money += price
                gems += bonus
                tx.synthesis_delete_character(user, *pair)
                continue
            if action == "update_favorites_user_stock":
                value = row.get("favorites")
                if type(value) is not int or value not in (0, 1):
                    raise ValueError("invalid favorite flag")
                unit["favorites"] = value
            else:
                unit["new_flag"] = False
            tx.synthesis_update_character(user, *pair, unit)
        if selling:
            balance = wallet.change(tx, user, money=money, anitama=gems)
            return {"ryo": money, "new_ryo": balance["money"],
                    "anitama": gems, "new_anitama": balance["anitama"]}
    return {}
