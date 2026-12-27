"""Boss order receipts. No other billed product has a trusted verifier."""
import re
import uuid

import database.activities
from game import gacha
from game import server_clock

RETRY_SECONDS = 60
APPLY = {"apply_bill_item", "apply_bill_item_unity", "apply_bill_gacha",
         "apply_bill_boss_gacha", "apply_bill_stepup_gacha"}


class PaymentUnavailable(LookupError):
    """No verified platform checkout is available for this product."""


def create(db, user, action, data, catalog):
    if action == "create_bill_item":
        sale, quantity, sub = (data.get(k) for k in ("sale_id", "quantity", "sub_id"))
        if (any(type(i) is not int or not -2**31 <= i < 2**31 for i in (sale, quantity, sub))
                or sale < 0 or not 1 <= quantity <= 99):
            raise ValueError("invalid purchase")
    if action != "create_bill_boss_gacha":
        raise PaymentUnavailable(action)
    target = data.get("chara_id")
    if type(target) is not int or not 0 < target < 2**31:
        raise ValueError("invalid boss target")
    key = data.get("local_request_id")
    if "local_request_id" in data and (not isinstance(key, str) or not re.fullmatch(r"[\w-]{1,128}", key)):
        raise ValueError("invalid order key")
    with database.activities.transaction(db) as tx:
        if not tx.save_exists(user):
            raise LookupError("missing save")
        now = server_clock.unix_seconds()
        price, _, _, _ = gacha.boss_pool(tx, catalog, target, now)
        capture = gacha.capture_for(tx, user, target, data.get("area_id"))
        if not price or (capture and gacha.boss_free(tx, user, target)):
            raise gacha.BossUnavailable("Free Boss draw does not use an order")
        order = ("boss_gacha", price, 1, target)
        old = tx.receipt(user, key, order, now - RETRY_SECONDS)
        if old and capture and old[0] != capture.get("order"):
            if key is not None:
                raise LookupError("order belongs to another capture")
            old = None
        if old:
            if old[1:] != order:
                raise LookupError("order conflict")
            return {"id": old[0]}
        # The project explicitly authorizes no-charge Boss orders only.
        order_id = "local-" + uuid.uuid4().hex
        tx.record(user, order_id, key, order, now)
        if capture:
            tx.store(user, "battle.capture", dict(capture, order=order_id))
        return {"id": order_id}


def apply(db, user, action, data, catalog):
    if action != "apply_bill_boss_gacha":
        raise PaymentUnavailable(action)
    receipt = data.get("transaction_id")
    if not isinstance(receipt, str) or not re.fullmatch(r"local-[0-9a-f]{32}", receipt):
        raise ValueError("invalid boss receipt")
    return gacha.fulfill_order(db, user, "boss_gacha", receipt, catalog)
