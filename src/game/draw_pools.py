"""卡池的入口、共享名单、抽取消耗和发布规则。"""

from typing import NamedTuple

from database import core, gacha as store
from game.tutorial import BLACK_SCROLL

SHARED_ROSTERS = {"rare_10": "rare"}

# 固定客户端入口与三期初始特赏。后续特赏编号不复用。
EXTRA_TABS = {
    "gold": "金", "silver": "银", "black": "黑", "wonder": "不可思議ガチャ",
    "rare": "稀有", "rare_10": "稀有十连", "absolute": "必得",
    "sengoku": "战国", "sengoku10": "战国十连", "limited_friend": "限定好友",
    "stepup2": "阶梯二", "stepup3": "阶梯三",
}
MEDAL_POOLS = {"medal": "幻玉", "tough_medal": "強敵幻玉"}
SHARED_PANEL_KINDS = ("box", *MEDAL_POOLS)
POOL_KINDS = ("friend", *SHARED_PANEL_KINDS, "stepup", "boss", "paid", *EXTRA_TABS)


class DrawCost(NamedTuple):
    material: str
    amount: int = 1
    item: int | None = None
    order: bool = False
    daily_free: int | None = None

    def summary(self):
        if self.material == "未配置":
            return self.material
        if not self.amount:
            return "订单" if self.order else "零消耗"
        return f"{self.material} ×{self.amount}" + (" / 订单" if self.order else "")


# 黑卷使用教程发放的 TICKET_9。[指南截图](../../docs/GUIDE_030.md) 只支持单次用量，材料 ID 按项目映射。
UNIT_COSTS = {
    "friend": DrawCost("友情点", 100), "limited_friend": DrawCost("友情点", 100),
    "gold": DrawCost("金卷", 1, 14), "silver": DrawCost("银卷", 1, 15),
    "black": DrawCost("黑卷", 1, BLACK_SCROLL), "wonder": DrawCost("神符", 100, 17),
    "medal": DrawCost("幻玉", 100, 18), "tough_medal": DrawCost("强敌幻玉", 100, 19),
}
# 按请求扣费。十连使用一张大券，特赏共用召集令状。订单标识仅用于配置。
REQUEST_COSTS = {
    "rare": DrawCost("小召集令状", item=3, order=True),
    "rare_10": DrawCost("大召集令状", item=4, order=True),
    "sengoku": DrawCost("小战国绘卷", item=24, order=True),
    "sengoku10": DrawCost("大战国绘卷", item=29, order=True),
    "stepup": DrawCost("特赏代用召唤券", item=3, order=True),
    "box": DrawCost("", 0), "paid": DrawCost("", 0, order=True),
    "absolute": DrawCost("", 0, order=True),
}


def supports_free_singles(kind):
    return kind in UNIT_COSTS or kind in ("rare", "sengoku") or is_step(kind)


def enabled_at(config, now):
    return bool(config.enabled) and (config.ends_at is None or now < config.ends_at)


def is_open(config, now):
    return enabled_at(config, now) and (config.starts_at is None or config.starts_at <= now)


def boss_cost(price, stock):
    if price is None or stock is None:
        return DrawCost("未配置", 0)
    return DrawCost("平台币", price, order=price > 0)


def draw_cost(connection, kind):
    if kind == "boss":
        return boss_cost(*store.boss_offer(connection))
    cost = UNIT_COSTS.get(kind) or REQUEST_COSTS["stepup" if is_step(kind) else kind]
    if not supports_free_singles(kind):
        return cost
    free = store.daily_free(connection, kind)
    return cost._replace(daily_free=free if free is not None else int(kind == "friend"))


def set_daily_free(connection, kind, count):
    if not supports_free_singles(kind) or type(count) is not int or not 0 <= count < 2**31:
        raise ValueError("无效的每日免费单抽次数")
    store.save_daily_free(connection, kind, count)


def roster_kind(kind):
    return SHARED_ROSTERS.get(kind, kind)


def is_step(kind):
    return kind == "stepup" or (kind.startswith("stepup") and kind[6:].isdecimal())


def step_number(kind):
    return 1 if kind == "stepup" else int(kind[6:])


def create_pool(path, title, kind="stepup"):
    if not isinstance(title, str) or not title.strip() or not title.isprintable() or len(title) > 100:
        raise ValueError("请填写有效卡池名称")
    with core.transaction(path) as connection:
        if kind == "stepup":
            numbers = [step_number(key) for key in store.roster_keys(connection, "stepup")]
            group = max(numbers, default=0) + 1
            if group >= 2**31:
                raise ValueError("特赏编号已用尽")
            kind = f"stepup{group}"
        elif kind not in POOL_KINDS or is_step(kind) or kind in store.read_configs(connection):
            raise ValueError("卡池入口无效或已存在")
        store.create_pool(connection, roster_kind(kind), kind, title.strip(), "対象の武将から抽選")
        return {"kind": kind, "title": title.strip()}


def delete_pool(path, kind):
    with core.transaction(path) as connection:
        return delete_locked(connection, kind)


def delete_locked(connection, kind):
    if not isinstance(kind, str) or not store.delete_pool(connection, kind, remove_offer=kind == "boss"):
        raise ValueError("卡池不存在")
    key = roster_kind(kind)
    if not any(roster_kind(other) == key for other in store.read_configs(connection)):
        store.clear_roster(connection, key)
    return {"deleted": kind}


def read_roster(connection, kind):
    if not isinstance(kind, str) or not store.has_pool(connection, kind):
        raise ValueError("卡池不存在")
    key = roster_kind(kind)
    revision = store.roster_revision(connection, key)
    return roster(revision, store.draw_weights(connection, key))


def roster(revision, weights):
    entries = [{"id": char, "weight": weight} for char, weight in weights.items()]
    return {"revision": revision, "entries": entries}


def pools_for(path, kind):
    with core.transaction(path, write=False) as connection:
        return read_roster(connection, kind)


def save_pools(path, kind, entries, expected, eligible):
    with core.transaction(path) as connection:
        return replace_roster(connection, kind, entries, expected, eligible)


def replace_roster(connection, kind, entries, expected, eligible):
    if type(expected) is not int or not 0 <= expected < 2**53 or not isinstance(entries, list):
        raise ValueError("卡池版本或名单无效")
    rows = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"id", "weight"}:
            raise ValueError("卡池条目无效")
        key, weight = entry["id"], entry["weight"]
        if type(key) is not int or key not in eligible or key in rows:
            raise ValueError("武将不可用或重复，请重新读取并检查名单")
        if type(weight) is not int or not 1 <= weight <= 1000000:
            raise ValueError("权重须为 1 至 1000000 的整数")
        if kind == "box" and weight != 1:
            raise ValueError("该卡池仅支持名单")
        rows[key] = weight
    read_roster(connection, kind)
    save_entries(connection, roster_kind(kind), rows.items(), expected)
    return read_roster(connection, kind)


def save_entries(connection, key, rows, expected):
    if store.advance(connection, key, expected) != 1:
        raise ValueError("卡池已被修改，请重新读取后再编辑")
    store.replace_entries(connection, key, rows)
    store.disable_empty(connection, SHARED_ROSTERS)


def config(connection, kind):
    row = store.config(connection, kind)
    if row is None:
        raise LookupError("draw configuration unavailable")
    return row


def boss_configuration(connection, *, shared=False):
    # 抽取与编辑按同一顺序锁定配置、名单和价格。
    if shared:
        connection = store.shared_config(connection)
    return config(connection, "boss"), store.draw_weights(connection, "boss"), store.boss_offer(connection)
