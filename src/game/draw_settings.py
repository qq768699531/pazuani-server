"""初始卡池与后台发布共用同一套开放条件和事务校验。"""

from database import core, gacha as store, tables
from database.core import revision
from database.gacha import (
    boss_configuration, boss_offer, close_shared_pools, config as draw_config, read_configs, set_boss_offer,
)
from game import draw_pools, server_clock
from game.draw_pools import SHARED_PANEL_KINDS, boss_cost, draw_cost, is_step, roster_kind, set_daily_free


def _settings(row):
    # 表单版本只包含可编辑字段，保持字段顺序与切换确认令牌一致。
    return row.title, row.description, row.starts_at, row.ends_at, row.enabled


def _panel_conflicts(db, kind, start, end, now):
    # v63000 仅有一个 box 面板。项目规则允许错峰，切换前须确认重叠的池。
    if kind not in SHARED_PANEL_KINDS:
        return {}
    return {other: config for other, config in read_configs(db).items()
            if other != kind and other in SHARED_PANEL_KINDS and draw_pools.enabled_at(config, now)
            and (end is None or config.starts_at is None or config.starts_at < end)
            and (config.ends_at is None or start is None or start < config.ends_at)}


def read(db, kind, eligible=None):
    if not isinstance(kind, str):
        raise ValueError("未知卡池类型")
    try:
        if kind == "boss":
            config, weights, (price, stock) = boss_configuration(db)
            cost = boss_cost(price, stock)
        else:
            config = draw_config(db, kind)
            weights = store.draw_weights(db, roster_kind(kind))
            cost = draw_cost(db, kind)
    except LookupError:
        raise ValueError("未知卡池类型") from None
    now = server_clock.unix_seconds()
    empty = not weights or (eligible is not None and eligible.isdisjoint(weights))
    values = dict(title=config.title, description=config.description, starts_at=config.starts_at,
                  ends_at=config.ends_at, enabled=not empty and draw_pools.enabled_at(config, now))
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


def gacha_kinds(path, eligible, step_eligible):
    """Use the same effective switch as the editor, including scheduled pools."""
    with core.transaction(path, write=False) as db:
        now = server_clock.unix_seconds()
        kinds = []
        for kind, config in read_configs(db).items():
            allowed = step_eligible if is_step(kind) else eligible
            enabled = draw_pools.enabled_at(config, now) and not allowed.isdisjoint(store.draw_weights(db, roster_kind(kind)))
            if kind == "boss" and None in boss_offer(db):
                enabled = False
            kinds.append(dict(kind=kind, title=config.title, enabled=enabled, ends_at=config.ends_at,
                              cost=draw_cost(db, kind).summary()))
        return dict(kinds=kinds, server_time=now)


def gacha_config(path, kind="friend", *, eligible=None):
    with core.transaction(path, write=False) as db:
        return read(db, kind, eligible)


def update_gacha_config(path, changes, expected, kind="friend", *, eligible=None):
    with core.transaction(path) as db:
        return update(db, changes, expected, kind, eligible)


def _pool_form(db, kind, eligible):
    config = read(db, kind, eligible)
    roster = draw_pools.read_roster(db, kind)
    sequence = db.fetch(tables.DrawPoolConfig, tables.DrawPoolConfig.sequence_no, kind=kind).fetchone()[0]
    token = revision((sequence, config["revision"], config["switch_token"], roster["revision"]))
    return dict(config["values"], kind=kind, sequence_no=sequence, form_revision=token,
                entries=roster["entries"], cost=config["cost"], empty=bool(config["empty"]),
                conflicts=config["conflicts"])


def pool_form(path, kind, eligible):
    with core.transaction(path, write=False) as db:
        return _pool_form(db, kind, eligible)


def edit_pool(path, kind, expected, changes, eligible, *, delete=False):
    """Lock and version the config and shared roster together before any writes."""
    with core.transaction(path) as db:
        current = _pool_form(db, kind, eligible)
        if current["form_revision"] != expected:
            raise ValueError("pool changed since it was loaded")
        if delete:
            return draw_pools.delete_locked(db, kind)
        if not isinstance(changes, dict) or not changes:
            raise ValueError("卡池修改不能为空")
        settings = dict(changes)
        if "entries" in settings:
            roster = draw_pools.read_roster(db, kind)
            draw_pools.replace_roster(db, kind, settings.pop("entries"), roster["revision"], eligible)
        if settings:
            # An empty roster can close both rare tabs. Validate the new effective
            # state inside the same transaction so filling and enabling is atomic.
            config = read(db, kind, eligible)
            if "confirm_switch" in settings:
                if settings.pop("confirm_switch") is not True or settings != {"enabled": True} or not config["switch_token"]:
                    raise ValueError("请单独确认共用入口切换")
                settings["switch_token"] = config["switch_token"]
            elif "switch_token" in settings:
                raise ValueError("请在表单中确认切换")
            update(db, settings, config["revision"], kind, eligible)
        return _pool_form(db, kind, eligible)
