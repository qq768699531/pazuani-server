"""Mobage order receipts. Boss orders settle without payment by project rule."""
import re
import uuid

import database.activities
import gacha
import server_clock
import shop_catalog
import wallet

RETRY_SECONDS = 60
PRODUCTS = set(range(23)) | {46, 47, 48, 49, 60, 61, 63}
APPLY = {"apply_bill_item", "apply_bill_item_unity", "apply_bill_gacha",
         "apply_bill_boss_gacha", "apply_bill_stepup_gacha"}


def _grant(tx, user, sale, quantity, sub):
    def give(kind, name, count):
        tx.grant_item(user, kind, name, count, shop_catalog.ICONS[kind])

    wallet.change(tx, user, money=1000 * quantity, anitama=100 * quantity)
    if sale in (0, 20, 63, 61):
        tx.add(user, "evo_capacity" if sale == 61 else "capacity",
               (50 if sale == 63 else 5)*quantity, 1200)
    elif sale == 60:
        if sub not in shop_catalog.BAGS or quantity != 1 or tx.value(user, f"bag.{sub}"):
            raise LookupError("unavailable lucky bag")
        for item in shop_catalog.contents(sub)["m_contents_list"]:
            give(item["item_id"], item["item_name"], item["item_num"])
        tx.add(user, f"bag.{sub}", quantity)
    else:
        for base, kind, name in ((1, 0, "士気回復"), (5, 1, "復活"), (12, 8, "捕獲"), (46, 11, "闘志回復")):
            if base <= sale < base+4:
                give(kind, name, quantity*(1, 3, 5, 10)[sale-base])
                break
        else:
            if sale in (9, 10, 11):
                give(sale-4, "説得", quantity)
            else:
                give(4 if sale in (17, 19, 22) else 3, "レア召喚", quantity)


def create(db, user, action, data, catalog):
    mode = action.removeprefix("create_bill_")
    if mode == "stepup_gacha":
        gacha.validate_stepup(data, use_item=False)
    sale = data.get("sale_id") if mode == "item" else data.get("gacha_id", 1)
    quantity = data.get("quantity") if mode == "item" else data.get("num", 1)
    sub = data.get("sub_id", -1) if mode == "item" else data.get("chara_id", -1)
    if mode == "item" and not {"quantity", "sub_id"} <= data.keys():
        raise ValueError("incomplete order")
    if (any(type(i) is not int or not -2**31 <= i < 2**31 for i in (sale, quantity, sub))
            or sale < 0 or not 1 <= quantity <= 99 or (mode == "item" and sale not in PRODUCTS)):
        raise ValueError("invalid purchase")
    if mode != "item":
        if quantity not in ((1, 10) if mode == "gacha" else (1,)):
            raise ValueError("invalid draw size")
    if mode == "gacha":
        sub = -1 if sale == 1 else gacha.TAB_ORDER
    key = data.get("local_request_id")
    if "local_request_id" in data and (not isinstance(key, str) or not re.fullmatch(r"[\w-]{1,128}", key)):
        raise ValueError("invalid order key")
    with database.activities.transaction(db) as tx:
        if not tx.save_exists(user):
            raise LookupError("missing save")
        now = server_clock.unix_seconds()
        if mode == "boss_gacha":
            sale, _, _, _ = gacha.boss_pool(tx, catalog, sub, now)
            if not sale:
                raise gacha.BossUnavailable("Free Boss draw does not use an order")
        order = (mode, sale, quantity, sub)
        old = tx.receipt(user, key, order, now-RETRY_SECONDS)
        if old:
            if old[1:] != order:
                raise LookupError("order conflict")
            return {"id": old[0]}
        if mode not in ("item", "boss_gacha"):
            kind, _ = gacha.order_pool(mode, sale, quantity)
            if not tx.draw_config(kind).is_open(now):
                raise LookupError("outside draw period")
            pool, _ = gacha.configured_pool(tx, catalog, kind)
            if not pool:
                raise LookupError("unavailable draw")
        order_id = "local-" + uuid.uuid4().hex
        tx.record(user, order_id, key, order, now)
        if mode == "item":
            _grant(tx, user, sale, quantity, sub)
        elif mode in ("gacha", "stepup_gacha"):
            # Only archived draw simulations grant test currency. Boss fulfillment
            # occurs once on apply_bill_boss_gacha without any wallet movement.
            wallet.change(tx, user, money=1000, anitama=100)
        return {"id": order_id}


def apply(db, user, action, data, catalog):
    receipt = data.get("transaction_id")
    if not isinstance(receipt, str) or not re.fullmatch(r"local-[0-9a-f]{32}", receipt):
        raise ValueError("invalid test receipt")
    mode = action.removeprefix("apply_bill_").removesuffix("_unity")
    with database.activities.transaction(db) as tx:
        order = tx.lookup(user, receipt, mode)
        if not order:
            raise LookupError("unknown test receipt")
        if mode == "item":
            # Test checkout grants once at creation. Acknowledgement closes
            # the retry window without granting again or invalidating the receipt.
            tx.put(user, "item.applied." + receipt, 1)
            return {"status": "OK"}
    if not catalog:
        raise LookupError("unavailable pool")
    draw_mode = {"gacha": "campaign", "stepup_gacha": "stepup", "boss_gacha": "boss"}[mode]
    units = gacha.draw(db, user, order[1], catalog=catalog, random_pool=True,
                       mode=draw_mode, target=order[2], receipt=receipt)
    return gacha.response(draw_mode, units, target=order[2])
