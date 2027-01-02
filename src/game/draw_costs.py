"""抽取预览、订单和实际扣费共享的库存及材料条件。"""

from game import counters, draw_pools, shop_limits
from game.player import consume_item, usable_item_count


class MissingTicket(LookupError):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def remaining_free_singles(tx, user, kind, cost, now):
    # 每池按 UTC 日记录已用次数，调整上限不重置进度。
    if not cost.daily_free:
        return 0
    if tx.value(user, f"gacha.{kind}.free_day", -1) != now // 86400:
        return cost.daily_free
    used = tx.value(user, f"gacha.{kind}.free_used")
    return max(0, cost.daily_free - used)


def ticket_draws(tx, user, kind, now):
    # 券入口只有 num，表示可用的非订单抽取次数，不向库存写入代用券。
    if stock_blocked(tx, user):
        return 0
    cost = draw_pools.draw_cost(tx, kind)
    free = remaining_free_singles(tx, user, kind, cost, now)
    return min(2**31 - 1, usable_item_count(tx, user, cost.item) + free)


def material_balance(tx, user, cost):
    if cost.item is not None:
        return usable_item_count(tx, user, cost.item)
    return tx.value(user, "friend") if cost.amount else 0


def stock_blocked(tx, user):
    # MyPageGachaTop checks IsStockCharaOverLitleTooMuch (0x731710–0x731728)
    # before opening the draw action. Boss draws have their own entry rules.
    return tx.character_count(user) >= shop_limits.saved_limits(tx, user)["storage"] + 50


def material_panel(tx, user, kind, now):
    """只展示余额足够且当前请求线路支持的单抽或十连。"""
    cost = draw_pools.draw_cost(tx, kind)
    balance = material_balance(tx, user, cost)
    free = remaining_free_singles(tx, user, kind, cost, now) > 0
    if stock_blocked(tx, user):
        count = 0
    elif free:
        count = 1
    elif balance < cost.amount:
        count = 0
    elif kind != "wonder" and balance >= cost.amount * 10:
        count = 10
    else:
        count = 1
    params = dict(num=balance, defCost=cost.amount, nowCost=0 if free else cost.amount, numExec=count)
    if kind in ("friend", "limited_friend"):
        params["lunch"] = free
    return params


def charge(tx, user, kind, count, now):
    cost = draw_pools.draw_cost(tx, kind)
    required = cost.amount * (count if kind in draw_pools.UNIT_COSTS else 1)
    if not required:
        return
    if count == 1 and cost.daily_free:
        remaining = remaining_free_singles(tx, user, kind, cost, now)
        if remaining:
            counters.put(tx, user, f"gacha.{kind}.free_day", now // 86400)
            counters.put(tx, user, f"gacha.{kind}.free_used", cost.daily_free - remaining + 1)
            return
    balance = material_balance(tx, user, cost)
    if balance < required:
        raise MissingTicket(kind, "insufficient draw materials")
    if cost.item is None:
        counters.put(tx, user, "friend", balance - required)
    elif consume_item(tx, user, cost.item, required) != cost.item:
        raise MissingTicket(kind, "invalid draw material")
