"""Server-issued, no-charge grants for the personal 6.3.0 client."""
import re
import uuid

import database.activities
from game import gacha
from game import play_actions
from game import server_clock
from game import shop_catalog

RETRY_SECONDS = 60
_COSTUME_APPLY = {"costume_change_bill_apply", "costume_change_bill_unity"}
APPLY = {*_COSTUME_APPLY, "apply_bill_item", "apply_bill_item_unity", "apply_bill_gacha",
         "apply_bill_boss_gacha", "apply_bill_stepup_gacha"}


class PaymentUnavailable(LookupError):
    """No verified platform checkout is available for this product."""


def _draw_order(tx, user, action, data, catalog, now):
    group = data.get("gacha_id")
    if action == "create_bill_stepup_gacha":
        gacha.validate_stepup(data, use_item=False)
        kind = gacha.step_kind(group)
        order = ("stepup_gacha", group, 1, data["real_gacha_id"])
    else:
        # NetworkManager.RequestBillGacha serializes use_item as an integer.
        # Both 戦国 buttons send num=1. The group determines the actual draw size.
        app_time = data.get("app_time")
        if (any(type(v) is not int for v in (group, data.get("use_item"), data.get("num"), app_time))
                or data["use_item"] != 0 or data["num"] != 1 or not -1 <= app_time < 2**31
                or group not in gacha.BILL_TABS):
            raise LookupError("invalid draw offer")
        kind, count, _ = gacha.BILL_TABS[group]
        order = ("gacha", group, count, data["num"])
    if not catalog or not gacha.published_pool(kind) or not tx.draw_config(kind).is_open(now):
        raise LookupError("unavailable draw")
    if not gacha.configured_pool(tx, catalog, kind)[0] or gacha.stock_blocked(tx, user):
        raise LookupError("unavailable draw")
    return order


def create(db, user, action, data, catalog):
    if action == "create_bill_item":
        sale, quantity, sub = (data.get(k) for k in ("sale_id", "quantity", "sub_id"))
        if (any(type(i) is not int or not -2**31 <= i < 2**31 for i in (sale, quantity, sub))
                or sale < 0 or not 1 <= quantity <= 99):
            raise ValueError("invalid purchase")
    elif action == "costume_change_bill":
        if not catalog or type(data.get("payment")) is not int or data["payment"] != 0:
            raise LookupError("unavailable appearance offer")
    elif action not in ("create_bill_boss_gacha", "create_bill_gacha", "create_bill_stepup_gacha"):
        raise PaymentUnavailable(action)
    key = data.get("local_request_id")
    if "local_request_id" in data and (not isinstance(key, str) or not re.fullmatch(r"[\w-]{1,128}", key)):
        raise ValueError("invalid order key")
    with database.activities.transaction(db) as tx:
        if not tx.save_exists(user):
            raise LookupError("missing save")
        now = server_clock.unix_seconds()
        capture = None
        if action == "create_bill_item":
            shop_catalog.purchase(tx, user, sale, quantity, sub, now, apply=False)
            order = ("item", sale, quantity, sub)
        elif action == "costume_change_bill":
            order = ("costume", *play_actions.costume_order(tx, user, data, catalog, apply=False))
        elif action == "create_bill_boss_gacha":
            target = data.get("chara_id")
            if type(target) is not int or not 0 < target < 2**31:
                raise ValueError("invalid boss target")
            price, _, _, _ = gacha.boss_pool(tx, catalog, target, now)
            level = data.get("chara_lv")
            capture = gacha.capture_for(tx, user, target, data.get("area_id"), level=level)
            if capture and level is None:
                raise gacha.BossUnavailable("Missing capture level")
            if not price or (capture and gacha.boss_free(tx, user, target)):
                raise gacha.BossUnavailable("Free Boss draw does not use an order")
            order = ("boss_gacha", price, 1, target)
        else:
            order = _draw_order(tx, user, action, data, catalog, now)
        old = tx.receipt(user, key, order, now - RETRY_SECONDS)
        if old and capture and old[0] != capture.get("order"):
            if key is not None:
                raise LookupError("order belongs to another capture")
            old = None
        if old:
            if old[1:] != order:
                raise LookupError("order conflict")
            return {"id": old[0]}
        order_id = "local-" + uuid.uuid4().hex
        tx.record(user, order_id, key, order, now)
        if capture:
            tx.store(user, "battle.capture", dict(capture, order=order_id))
        return {"id": order_id}


def apply(db, user, action, data, catalog):
    if action not in APPLY:
        raise PaymentUnavailable(action)
    receipt = data.get("transaction_id")
    if not isinstance(receipt, str) or not re.fullmatch(r"local-[0-9a-f]{32}", receipt):
        raise LookupError("invalid receipt")
    if action in _COSTUME_APPLY or action in ("apply_bill_item", "apply_bill_item_unity"):
        costume = action in _COSTUME_APPLY
        with database.activities.transaction(db) as tx:
            if not tx.save_exists(user):
                raise LookupError("missing save")
            order = tx.lookup(user, receipt, "costume" if costume else "item")
            if not order:
                raise LookupError("invalid item order")
            # RequestCostumeChangeBill 0x6C1184 saves em_id, serial_no,
            # and the wire model. ApplyBankTransaction2 echoes all three.
            if costume:
                params = tuple(data.get(f"transaction_param_{i}") for i in range(1, 4))
                if action == "costume_change_bill_apply" or any(v is not None for v in params):
                    if any(type(v) is not int for v in params) or params != tuple(order):
                        raise LookupError("costume order mismatch")
            key = "item.applied." + receipt
            if not tx.value(user, key):
                if costume:
                    if not catalog:
                        raise LookupError("missing character definitions")
                    selected = dict(em_id=order[0], serial_no=order[1], costume_change_id=order[2])
                    play_actions.costume_order(tx, user, selected, catalog, apply=True)
                else:
                    shop_catalog.purchase(tx, user, *order, server_clock.unix_seconds(), apply=True)
                tx.put(user, key, 1)
            return {} if costume else dict(status="OK")
    step = None
    if action == "apply_bill_stepup_gacha":
        step = data.get("real_gacha_id")
        if data.get("select_stepup") is not True or type(step) is not int:
            raise LookupError("missing step-up selection")
    return gacha.fulfill_order(db, user, action.removeprefix("apply_bill_"), receipt, catalog,
                               step_group=step)
