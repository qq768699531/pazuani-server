"""Android 6.3.0 character storage and sales."""
# MyPageCharaStorageRoom (0x564E40) 取回时逐项写 uid、chara_id、serial_no。
# 寄存没有相同的 uid 要求。取回时 uid 用于核对，不能代替实例序号。
# [资料来源](../../docs/SOURCES.md#编队与养成)

from database import core
from database.activities import Activities
from game import character_definitions, character_inventory, grace, shop_catalog, shop_limits, wallet

STORAGE_LIMIT = 500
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
    if storing and (tx.in_formation(user, *pair)
                    or pair == (tx.starter_character(user)[0], 0)):
        raise LookupError("protected character")
    tx.move_character(user, *pair, store=storing)


def _sale_price(tx, user, pair, unit):
    if unit.get("favorites"):
        raise character_inventory.FavoriteError("favorite character")
    if (unit.get("grace") or tx.in_formation(user, *pair)
            or pair == (tx.starter_character(user)[0], 0)):
        raise LookupError("protected character")
    # Android 6.3.0 SellList.CalcSellMoney (0x752154–0x752198) 在星级售价上加 AwakeParam.sell。
    # 本服按卡定价，星级价为零。em_money 是击败敌人的收入，不参与手动或自动出售。
    price = unit["awake_param"]["sell"]
    base = unit["param"]["anitama"]
    if any(type(n) is not int or n < 0 for n in (price, base)):
        raise ValueError("invalid sale price")
    return price, base


def _update_flags(tx, user, pair, unit, action, row):
    if action == "update_favorites_user_stock":
        value = row.get("favorites")
        if type(value) is not int or value not in (0, 1):
            raise ValueError("invalid favorite flag")
        unit["favorites"] = value
    else:
        unit["new_flag"] = False
    tx.update_character(user, *pair, unit)


def handle(db, user, action, payload, catalog):
    if action in ("chara_costume_list", "exchange_anitama_chara_status"):
        key = payload.get("em_id")
        if type(key) is not int or not catalog:
            raise ValueError("unknown character")
        if action == "exchange_anitama_chara_status":
            key = shop_catalog.exchange_character(catalog, key)
            return character_definitions.stock_character(catalog, key, db=db)
        if key not in catalog:
            raise ValueError("unknown character")
        serial = payload.get("serial_no")
        if type(serial) is not int or serial < 0 or catalog[key].get("resource_only") or key in grace.FOX_IDS:
            raise LookupError("unknown costume target")
        with core.transaction(db, Activities, write=False) as tx:
            unit = character_inventory.stock_instance(tx, user, key, serial)
            tickets = tx.value(user, COSTUME_TICKET)
        if not unit:
            raise LookupError("unknown costume target")
        # Only the configured costume is selectable alongside the base model.
        models = costume_models(catalog[key])
        return {"modelIdList": models, "costume_change_id": unit.get("costume_change_id", 0),
                "costume_change_price": 200, "costume_change_ticket": tickets}
    rows = payload.get("chara_list")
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
    with core.transaction(db, Activities) as tx:
        if not tx.save_exists(user):
            raise LookupError("save unavailable")
        if storing and tx.storage_size(user) + len(rows) > STORAGE_LIMIT:
            raise LookupError("storage full")
        if retrieving:
            if tx.character_count(user) + len(rows) > shop_limits.saved_limits(tx, user)["storage"]:
                raise LookupError("active stock full")
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("invalid character")
            pair = row.get("chara_id"), row.get("serial_no")
            if any(type(v) is not int or not 0 <= v < 2**31 for v in pair) or pair in seen:
                raise ValueError("invalid character identity")
            seen.add(pair)
            unit = character_inventory.stock_instance(tx, user, *pair, stored=stored)
            if not unit:
                # 强化结果页可能迟到确认已消耗素材的 NEW。只处理曾发放且已离开库存的序号。
                if action == "update_newflag_user_stock" and not stored and tx.retired_serial(user, *pair):
                    uid = row.get("uid", 0)
                    if type(uid) is int and (uid == 0 or uid == catalog[pair[0]]["model_id"]):
                        continue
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
                tx.delete_character(user, *pair)
                continue
            _update_flags(tx, user, pair, unit, action, row)
        if selling:
            balance = wallet.change(tx, user, money=money, anitama=gems)
            return {"ryo": money, "new_ryo": balance["money"],
                    "anitama": gems, "new_anitama": balance["anitama"]}
    return {}
