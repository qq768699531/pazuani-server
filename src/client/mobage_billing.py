"""Server-issued, no-charge grants for the personal 6.3.0 client."""
import re

from client import draw_protocol
from game import gacha, orders

_COSTUME_APPLY = {"costume_change_bill_apply", "costume_change_bill_unity"}
APPLY = {*_COSTUME_APPLY, "apply_bill_item", "apply_bill_item_unity", "apply_bill_gacha",
         "apply_bill_boss_gacha", "apply_bill_stepup_gacha"}


class PaymentUnavailable(LookupError):
    """No verified platform checkout is available for this product."""


def create(db, user, action, data, catalog):
    if action == "create_bill_item":
        product = "item"
        sale, quantity, sub = (data.get(k) for k in ("sale_id", "quantity", "sub_id"))
        if (any(type(i) is not int or not -2**31 <= i < 2**31 for i in (sale, quantity, sub))
                or sale < 0 or not 1 <= quantity <= 99):
            raise ValueError("invalid purchase")
    elif action == "costume_change_bill":
        product = "costume"
        if not catalog or type(data.get("payment")) is not int or data["payment"] != 0:
            raise LookupError("unavailable appearance offer")
    elif action == "create_bill_stepup_gacha":
        product = "stepup_gacha"
        draw_protocol.validate_stepup(data, use_item=False)
    elif action == "create_bill_gacha":
        product = "gacha"
        # NetworkManager.RequestBillGacha sends num=1 even for a ten-draw tab.
        fields = ("gacha_id", "use_item", "num", "app_time")
        if (any(type(data.get(k)) is not int for k in fields) or data["use_item"] != 0
                or data["num"] != 1 or not -1 <= data["app_time"] < 2**31):
            raise LookupError("invalid draw offer")
    elif action == "create_bill_boss_gacha":
        product = "boss_gacha"
    else:
        raise PaymentUnavailable(action)
    key = data.get("local_request_id")
    if "local_request_id" in data and (not isinstance(key, str) or not re.fullmatch(r"[\w-]{1,128}", key)):
        raise ValueError("invalid order key")
    return {"id": orders.create(db, user, key, product, data, catalog)}


def apply(db, user, action, data, catalog):
    if action not in APPLY:
        raise PaymentUnavailable(action)
    receipt = data.get("transaction_id")
    if not isinstance(receipt, str) or not re.fullmatch(r"local-[0-9a-f]{32}", receipt):
        raise LookupError("invalid receipt")
    if action in _COSTUME_APPLY or action in ("apply_bill_item", "apply_bill_item_unity"):
        costume = action in _COSTUME_APPLY
        # RequestCostumeChangeBill 0x6C1184 saves em_id, serial_no and the wire model.
        # ApplyBankTransaction2 echoes all three.
        params = None
        if costume:
            values = tuple(data.get(f"transaction_param_{i}") for i in range(1, 4))
            if action == "costume_change_bill_apply" or any(v is not None for v in values):
                params = values
        orders.fulfill_purchase(db, user, receipt, catalog, costume=costume, params=params)
        return {} if costume else dict(status="OK")
    step = None
    if action == "apply_bill_stepup_gacha":
        step = data.get("real_gacha_id")
        if data.get("select_stepup") is not True or type(step) is not int:
            raise LookupError("missing step-up selection")
    draw = gacha.fulfill_order(db, user, action.removeprefix("apply_bill_"), receipt, catalog,
                               step_group=step)
    return draw_protocol.response(draw)
