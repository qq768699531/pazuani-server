"""本地进化素材库存；出售单价及余额由本地数据提供，原服务规则未确认。"""

from database import core
from database.inventory import InventoryTransaction
from game import wallet
from game.domain.numeric_rules import MAX_CLIENT_INT as MAX_INT

FIELDS = (
    "evo_item_id", "evo_item_num", "entry_date", "ctgry_id", "icon_id",
    "price", "anitama", "evolveitem_name", "evolveitem_message", "got_flag",
)


def stock(db, user_id):
    with core.transaction(db, InventoryTransaction, write=False) as transaction:
        if not transaction.save_exists(user_id):
            return None
        rows = transaction.evolution_items(user_id)
    result = []
    for row in rows:
        item = dict(zip(FIELDS, row))
        item["got_flag"] = bool(item["got_flag"])
        result.append(item)
    return result


def sell(db, user_id, item_id, num):
    if (type(item_id) is not int or not 0 <= item_id <= MAX_INT
            or type(num) is not int or not 1 <= num <= MAX_INT):
        raise ValueError("invalid evolution item sale")
    with core.transaction(db, InventoryTransaction) as transaction:
        if not transaction.save_exists(user_id):
            return None
        item = transaction.evolution_item_sale_data(user_id, item_id)
        if item is None or item[0] < num:
            raise LookupError("insufficient evolution items")
        transaction.ensure_wallet(user_id, money=0, anitama=0)
        balance = transaction.wallet_balance(user_id)
        sell_money, sell_anitama = item[1] * num, item[2] * num
        transaction.deduct_evolution_items(user_id, item_id, num)
        updated = wallet.apply_change(transaction, user_id, balance, sell_money, sell_anitama)
        return {"sell_money": sell_money, "new_money": updated["money"],
                "sell_anitama": sell_anitama, "new_anitama": updated["anitama"]}
