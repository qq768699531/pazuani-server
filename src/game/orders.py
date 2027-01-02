"""订单建立、重试与物品发放在玩家事务内完成。"""

import uuid

from database import core
from database.activities import Activities
from database.gacha import GachaTransaction
from game import counters, draw_pools, gacha, play_actions, server_clock, shop_catalog

RETRY_SECONDS = 60
CANCELED = "bank.canceled."
APPLIED = "item.applied."
BILL = "bill:"


def previous(tx, user, key, order, cutoff):
    if key is not None:
        return tx.keyed_order(user, key)
    return tx.unmarked_order(user, (CANCELED, APPLIED), BILL, matching=order, after=cutoff)


def lookup(tx, user, receipt, mode):
    row = tx.order_details(user, receipt, mode, CANCELED)
    return row[:3] if row and not row[3] else None


def _bank_order(tx, user, receipt):
    if receipt is None:
        row = tx.unmarked_order(user, (CANCELED, APPLIED), BILL)
        return (row[0], row[1], "open", row[4]) if row else None
    row = tx.order_marks(user, receipt, (CANCELED, APPLIED), BILL)
    if row:
        mode, target, canceled, applied, drawn = row
        state = "canceled" if canceled else "closed" if applied or drawn else "open"
        return receipt, mode, state, target


def _draw_order(tx, user, product, group, catalog, now):
    if product == "stepup_gacha":
        kind = gacha.step_kind(group)
        order = (product, group, 1, group)
    elif product == "gacha" and group in gacha.BILL_TABS:
        kind, count, _ = gacha.BILL_TABS[group]
        order = (product, group, count, 1)
    else:
        raise LookupError("invalid draw offer")
    if not catalog or not gacha.published_pool(kind) or not draw_pools.is_open(draw_pools.config(tx, kind), now):
        raise LookupError("unavailable draw")
    if not gacha.configured_pool(tx, catalog, kind)[0] or gacha.stock_blocked(tx, user):
        raise LookupError("unavailable draw")
    return order


def create(db, user, key, product, data, catalog):
    with core.transaction(db, Activities) as tx:
        if not tx.save_exists(user):
            raise LookupError("missing save")
        now = server_clock.unix_seconds()
        capture = None
        if product == "item":
            sale, quantity, sub = data["sale_id"], data["quantity"], data["sub_id"]
            shop_catalog.purchase(tx, user, sale, quantity, sub, now, apply=False)
            order = ("item", sale, quantity, sub)
        elif product == "costume":
            order = ("costume", *play_actions.costume_order(tx, user, data, catalog, apply=False))
        elif product == "boss_gacha":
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
            order = _draw_order(tx, user, product, data.get("gacha_id"), catalog, now)
        old = previous(tx, user, key, order, now - RETRY_SECONDS)
        if old and capture and old[0] != capture.get("order"):
            if key is not None:
                raise LookupError("order belongs to another capture")
            old = None
        if old:
            if old[1:] != order:
                raise LookupError("order conflict")
            return old[0]
        order_id = "local-" + uuid.uuid4().hex
        tx.record(user, order_id, key, order, now)
        if capture:
            tx.store(user, "battle.capture", dict(capture, order=order_id))
        return order_id


def fulfill_order(db, user, product, receipt, catalog, *, step_group=None):
    """Read the order once under the same lock as replay and inventory writes."""
    if product not in ("boss_gacha", "stepup_gacha", "gacha"):
        raise LookupError("unknown draw product")
    with core.transaction(db, GachaTransaction) as transaction:
        if not transaction.save_exists(user):
            raise LookupError("missing save")
        order = lookup(transaction, user, receipt, product)
        if not order:
            raise LookupError("unknown draw receipt")
        return gacha.draw_order(transaction, user, product, order, BILL + receipt, receipt, catalog, step_group)


def fulfill_purchase(db, user, receipt, catalog, *, costume, params):
    with core.transaction(db, Activities) as tx:
        if not tx.save_exists(user):
            raise LookupError("missing save")
        order = lookup(tx, user, receipt, "costume" if costume else "item")
        if not order:
            raise LookupError("invalid item order")
        if params is not None and (any(type(v) is not int for v in params) or params != tuple(order)):
            raise LookupError("costume order mismatch")
        key = APPLIED + receipt
        if not tx.value(user, key):
            if costume:
                if not catalog:
                    raise LookupError("missing character definitions")
                selected = dict(em_id=order[0], serial_no=order[1], costume_change_id=order[2])
                play_actions.costume_order(tx, user, selected, catalog, apply=True)
            else:
                shop_catalog.purchase(tx, user, *order, server_clock.unix_seconds(), apply=True)
            counters.put(tx, user, key, 1)


def _find(tx, user, receipt, cancel):
    order = _bank_order(tx, user, receipt)
    while order and order[1] in ("boss_gacha", "gacha", "stepup_gacha", "item", "costume"):
        if order[1] == "boss_gacha" and order[2] == "open" and not cancel:
            target = order[3]
            try:
                gacha.capture_for(tx, user, target, None, receipt=order[0])
            except gacha.BossUnavailable:
                if receipt is not None:
                    raise
                # Pending lookup selects the oldest order. A superseded
                # encounter must not hide the active encounter's receipt.
                counters.put(tx, user, CANCELED + order[0], 1)
                order = _bank_order(tx, user, None)
                continue
        return order[:3]
    raise LookupError("no matching order")


def update(db, user, receipt, *, cancel=False, close=False, inspect=False):
    with core.transaction(db, Activities) as tx:
        if not tx.save_exists(user):
            raise LookupError("missing save")
        receipt, _, state = _find(tx, user, receipt, cancel)
        if cancel:
            if state == "closed":
                raise LookupError("already fulfilled")
            if state == "open":
                counters.put(tx, user, CANCELED + receipt, 1)
                state = "canceled"
        elif close and state == "open":
            raise LookupError("not yet fulfilled")
        elif not inspect and state == "canceled":
            raise LookupError("order canceled")
        return receipt, state
