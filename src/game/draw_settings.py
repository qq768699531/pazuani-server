"""初始卡池与后台发布共用同一套开放条件和事务校验。"""

from database import tables
from database.core import revision
from database.gacha import (
    SHARED_PANEL_KINDS, close_shared_pools, config as draw_config, boss_configuration, boss_cost,
    draw_cost, draw_weights, read_configs, set_boss_offer, set_daily_free,
)
from game import server_clock


def _settings(row):
    # 表单版本只包含可编辑字段，保持字段顺序与切换确认令牌一致。
    return row.title, row.description, row.starts_at, row.ends_at, row.enabled


def _panel_conflicts(db, kind, start, end, now):
    # v63000 仅有一个 box 面板。项目规则允许错峰，切换前须确认重叠的池。
    if kind not in SHARED_PANEL_KINDS:
        return {}
    return {other: config for other, config in read_configs(db).items()
            if other != kind and other in SHARED_PANEL_KINDS and config.enabled_at(now)
            and (end is None or config.starts_at is None or config.starts_at < end)
            and (config.ends_at is None or start is None or start < config.ends_at)}


def read(db, kind, eligible=None):
    if not isinstance(kind, str):
        raise ValueError("未知卡池类型")
    if kind == "boss":
        config, weights, (price, stock) = boss_configuration(db)
        cost = boss_cost(price, stock)
    else:
        try:
            config = draw_config(db, kind)
        except LookupError:
            raise ValueError("未知卡池类型") from None
        weights = draw_weights(db, kind)
        cost = draw_cost(db, kind)
    now = server_clock.unix_seconds()
    empty = not weights or (eligible is not None and eligible.isdisjoint(weights))
    values = dict(title=config.title, description=config.description, starts_at=config.starts_at,
                  ends_at=config.ends_at, enabled=not empty and config.enabled_at(now))
    if kind == "boss":
        values.update(price=price, stock=stock)
        if price is None or stock is None:
            values["enabled"] = False
    if cost.daily_free is not None:
        values["daily_free"] = cost.daily_free
    conflicts = _panel_conflicts(db, kind, config.starts_at, config.ends_at, now)
    return {"values": values, "empty": empty, "server_time": now,
            "conflicts": {other: row.title for other, row in conflicts.items()},
            "switch_token": revision((kind, {key: _settings(row) for key, row in conflicts.items()})) if conflicts else None,
            "cost": cost.summary(), "material": cost.material, "item_id": cost.item,
            "revision": revision((kind, *_settings(config), empty, cost, values))}


def update(db, changes, expected, kind, eligible):
    fields = {"title", "description", "starts_at", "ends_at", "enabled", "daily_free", "switch_token"}
    if kind == "boss":
        fields.update(("price", "stock"))
    if not isinstance(changes, dict) or not changes or not set(changes) <= fields:
        raise ValueError("invalid gacha changes")
    current = read(db, kind, eligible)
    if current["revision"] != expected:
        raise ValueError("gacha configuration changed since it was loaded")
    values = {**current["values"], **changes}
    if type(values["enabled"]) is not bool:
        raise ValueError("invalid gacha enabled")
    if values["enabled"] and current["empty"]:
        raise ValueError("卡池为空，请先添加可抽取的武将并保存")
    start, end = values["starts_at"], values["ends_at"]
    if any(t is not None and (type(t) is not int or not 0 <= t < 2**31) for t in (start, end)):
        raise ValueError("开放时间超出客户端范围")
    if start is not None and end is not None and start >= end:
        raise ValueError("结束时间必须晚于开放时间")
    if any(not isinstance(values[key], str) or not values[key].strip() or len(values[key]) > maximum
           for key, maximum in (("title", 100), ("description", 1000))):
        raise ValueError("请检查卡池标题和说明")
    conflicts = _panel_conflicts(db, kind, start, end, current["server_time"]) if values["enabled"] else {}
    if "switch_token" in changes:
        if (set(changes) != {"enabled", "switch_token"} or not conflicts
                or changes["switch_token"] != current["switch_token"]):
            raise ValueError("共用入口的卡池已变化，请重新确认")
        close_shared_pools(db, conflicts)
    elif conflicts:
        raise ValueError("共用入口的开放时间与「" + next(iter(conflicts.values())).title + "」重叠")
    if kind == "boss":
        for field in ("price", "stock"):
            if field in changes and (type(changes[field]) is not int or not 0 <= changes[field] < 2**31):
                raise ValueError(f"invalid {field}")
        if values["enabled"] and None in (values["price"], values["stock"]):
            raise ValueError("请先填写首领召唤价格和 stock")
        if {"price", "stock"} & changes.keys():
            set_boss_offer(db, values["price"], values["stock"])
    if "daily_free" in changes:
        set_daily_free(db, kind, changes["daily_free"])
    db.change(
        tables.DrawPoolConfig,
        dict(title=values['title'], description=values['description'], starts_at=start, ends_at=end, enabled=int(values['enabled'])),
        kind=kind)
    result = read(db, kind, eligible)
    result["closed"] = list(conflicts)
    return result
