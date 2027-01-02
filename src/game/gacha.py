"""多类型抽取实现，规则和概率均不代表原版服务。"""

import random
import re
from dataclasses import dataclass, replace

from database import core
from database import definitions
from database.activities import Activities
from database.gacha import GachaTransaction
import database.gacha
import database.gift_store
from game import (
    character_definitions, character_inventory, character_synthesis, counters, draw_pools, grace,
    puzzle_rules, server_clock, shop_limits, stock_actions, wallet,
)
from game.domain import synthesis, training_cats
from game.domain.numeric_rules import is_client_int
from game.player import consume_item, usable_item_count


# v63000 EGachaId 与 GACHA_TYPE 分属不同线路。批量数量及消耗为项目规则。
CAMPAIGN = {
    32: ("box", 1), 999996: ("box", 10),
    16: ("gold", 1), 999999: ("gold", 10),
    17: ("silver", 1), 999998: ("silver", 10),
    24: ("black", 1), 999997: ("black", 10), 25: ("wonder", 1),
    33: ("limited_friend", 1), 999995: ("limited_friend", 10),
}
# 页签、每次发放数量、可替代订单的道具。
BILL_TABS = {
    group: (kind, count, draw_pools.REQUEST_COSTS[kind].item)
    for group, kind, count in ((3, "rare", 1), (5, "rare_10", 10), (26, "absolute", 1),
                               (28, "sengoku", 1), (30, "sengoku10", 10))
}
TICKETS = {kind: item for kind, _, item in BILL_TABS.values() if item}
STEP_KEYS = (25, 26, 27)
CAMPAIGN_BOSSES = (142, 149, 156, 163)


def published_pool(kind):
    """Pools served through the v63000 general draw page and campaign action."""
    return (kind in draw_pools.UNIT_COSTS or kind in TICKETS
            or kind == "box" or draw_pools.is_step(kind))


def step_kind(group):
    if type(group) is not int or not 1 <= group < 2**31:
        raise LookupError("invalid step-up group")
    return "stepup" if group == 1 else f"stepup{group}"


def steps(configs):
    groups = ((draw_pools.step_number(k), k) for k in configs if draw_pools.is_step(k))
    return dict(sorted(groups))


class RequestConflict(Exception):
    pass


def _validate_draw(user_id, count, request_id):
    if not isinstance(user_id, str) or not user_id or len(user_id.encode("utf-8")) > 256:
        raise ValueError("invalid user id")
    if type(count) is not int or count not in (1, 10):
        raise ValueError("invalid draw count")
    if request_id is not None and (not isinstance(request_id, str)
                                   or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", request_id)):
        raise ValueError("invalid local request id")


class MissingTicket(LookupError):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def visible_configs(tx, catalog, now, *, rosters=None):
    configs = {key: row for key, row in database.gacha.read_configs(tx).items() if published_pool(key)}
    for kind, config in configs.items():
        if not draw_pools.is_open(config, now):
            continue
        pool, weights = configured_pool(tx, catalog, kind)
        if not pool:
            configs[kind] = replace(config, enabled=0)
        elif rosters is not None:
            rosters[kind] = (pool, weights)
    return configs


def parameters(db, configs=None, now=None):
    # 参数接口按玩家状态、可用定义和开放时间补全页签。
    unavailable = {
        "num": 0, "title": "利用不可", "txt": "未対応",
        "defCost": 1, "nowCost": 1, "campaignTimer": 0,
        "pictureName": "", "start_date": 0, "end_date": 0, "numExec": 0,
    }
    if configs is None:
        configs = database.gacha.configs(db)
    now = server_clock.unix_seconds() if now is None else now
    config = configs.get("friend")
    friend = {
        **unavailable, "title": config.title if config else "休止中",
        "txt": config.description if config and draw_pools.is_open(config, now) else "休止中",
        "start_date": (config.starts_at or 0) if config else 0,
        "end_date": (config.ends_at or 0) if config else 0,
        "defCost": 0, "nowCost": 0,
        "lunch": False, "limited": 0, "maturi_txt": "",
    }
    # `rare` and `rare_10` are original gacha tab keys, unrelated to character stars.
    return {
        "friend": friend, "rare": None, "rare_10": None,
        "gold": unavailable.copy(), "silver": unavailable.copy(),
        "black": unavailable.copy(), "wonder": unavailable.copy(),
        "stepup": None, "absolute": None, "sengoku": None, "sengoku10": None,
        "box": {**unavailable, "boxReset": 0, "numRemain": 0, "soldOut": 1,
                "boxMode": 0, "medalName": ""},
        "gachaPossible": any(draw_pools.is_open(c, now) for c in configs.values()),
    }


def pool_ids(catalog):
    return [key for key, row in (catalog or {}).items()
            if key > 0 and not row.get("resource_only") and row.get("model_id", 0) > 0
            and "param" in row and "awake_param" in row]


def eligible_ids(catalog, kind):
    if not isinstance(kind, str):
        raise ValueError("未知卡池类型")
    keys = pool_ids(catalog)
    # 「黒/金/銀」留档的黒卷逐张限定具名六星。初始 named 全为 0，
    # 以发布名单为准，剔除未识别、强化和觉醒用卡；没有累计次数条件。
    if kind == "black":
        return [key for key in keys if catalog[key]["star_level"] == 6
                and catalog[key]["model_id"] not in training_cats.PROFILES
                and catalog[key]["model_id"] not in (788, 789, 790, 791)
                and catalog[key]["name"].strip() and not catalog[key]["name"].startswith("Character ")]
    if kind == "silver":
        return [key for key in keys if catalog[key]["name"].endswith(("＋", "+"))]
    if draw_pools.is_step(kind):
        return [key for key in keys if catalog[key]["param"]["rarity_id"] > 0]
    return keys


class BossUnavailable(LookupError):
    """A signed business error that identifies the missing Boss configuration."""


def boss_free(tx, user, target):
    # Racjin's FAQ confirms a first free draw. We scope it per player and
    # campaign commander, independently of the player's current capture.
    return not tx.value(user, f"boss.draw.{target}")


# MyPageBossGet 第 1326 行按 boss_get 分支。未抽中仍可查报价，首次免费资格另计。
def capture_for(tx, user, target, area, *, level=None, receipt=None):
    capture = tx.snapshot(user, "battle.capture")
    # Other operator-configured pools have no campaign capture requirement.
    if target not in CAMPAIGN_BOSSES and (not capture or capture["char"] != target):
        return None
    if not capture or capture["char"] != target or not capture.get("key"):
        raise BossUnavailable("No matching campaign capture")
    if receipt is not None:
        if capture.get("order") != receipt:
            raise BossUnavailable("Capture does not match order")
    elif type(area) is not int or capture["area"] != area:
        raise BossUnavailable("Capture does not match area")
    if level is not None and (type(level) is not int or capture["level"] != level):
        raise BossUnavailable("Capture does not match level")
    return capture


def boss_panel(db, user, catalog, target, area):
    with core.transaction(db, Activities, write=False) as tx:
        if not tx.save_exists(user):
            raise LookupError("missing save")
        configuration = draw_pools.boss_configuration(tx)
        price, stock, _, _ = _boss_pool(configuration, catalog, target, server_clock.unix_seconds())
        if capture_for(tx, user, target, area) and boss_free(tx, user, target):
            price = 0
    return dict(cost=price, stock=stock, web_page_view_chara_id=target)


def boss_pool(tx, catalog, target, now):
    config = draw_pools.boss_configuration(tx, shared=True)
    return _boss_pool(config, catalog, target, now)


def _boss_pool(configuration, catalog, target, now):
    config, weights, (price, stock) = configuration
    if price is None or stock is None:
        raise BossUnavailable("Boss price or stock not configured")
    if not config or not draw_pools.is_open(config, now):
        raise BossUnavailable("Boss pool closed")
    pool, weights = _eligible_pool(weights, catalog, "boss")
    if target not in pool:
        raise BossUnavailable("Boss target unavailable")
    return price, stock, pool, weights


def configured_pool(tx, catalog, kind):
    """项目规则。面板、订单及发放共用资格筛选，不改变其他玩法的候选集。"""
    if draw_pools.is_step(kind):
        # The selector lists the entire three-step cycle. Advertising a
        # partial cycle also lets an old panel spend a ticket on step one.
        items = database.gift_store.items(tx)
        if any(key not in items or items[key][0] != key or not items[key][1].strip()
               for key in STEP_KEYS):
            return [], {}
    return _eligible_pool(database.gacha.draw_weights(tx, draw_pools.roster_kind(kind)), catalog, kind)


def guaranteed_pool(catalog, kind, pool):
    """Applicable only to the conditional 11th result or the third step."""
    if kind == "rare_10":
        return [key for key in pool if catalog[key]["star_level"] == 5]
    if draw_pools.is_step(kind):
        best = max(catalog[key]["param"]["rarity_id"] for key in pool)
        return [key for key in pool if catalog[key]["param"]["rarity_id"] == best]
    raise ValueError("draw has no guaranteed result")


def _eligible_pool(configured, catalog, kind):
    if not configured:
        return [], {}
    keys = [key for key in eligible_ids(catalog, kind) if key in configured]
    if kind == "rare_10" and not guaranteed_pool(catalog, kind, keys):
        return [], {}
    if draw_pools.is_step(kind):
        keys = sorted(keys, key=lambda key: (-catalog[key]["param"]["rarity_id"], key))
    return keys, configured


# 三种面板共用 box，客户端用 boxMode 与 boxReset 决定自动开关或补充按钮。
def friend_kind(configs):
    return "limited_friend" if "limited_friend" in configs else "friend"


def summary(db, user, catalog, *, selection_only=False):
    with core.transaction(db, Activities) as tx:
        now = server_clock.unix_seconds()
        configs = database.gacha.read_configs(tx)
        group, kind, config = 0, "stepup", None
        for key, name in steps(configs).items():
            if catalog and draw_pools.is_open(configs[name], now) and configured_pool(tx, catalog, name)[0]:
                group, kind, config = key, name, configs[name]
                break
        if not tx.save_exists(user):
            raise LookupError("missing save")
        if selection_only:
            return group
        friend = None
        for pool in ("limited_friend", "friend"):
            if (catalog and pool in configs and draw_pools.is_open(configs[pool], now)
                    and configured_pool(tx, catalog, pool)[0]):
                friend = material_panel(tx, user, pool, now)
                break
        return (config, friend, tx.value(user, "friend"), usable_item_count(tx, user, 3),
                usable_item_count(tx, user, 4), not tx.value(user, kind))


def active_panel_kind(configs, now):
    return next((kind for kind in draw_pools.SHARED_PANEL_KINDS
                 if kind in configs and draw_pools.is_open(configs[kind], now)), None)


def box_pool(tx, catalog, user, candidates=None):
    # 已开启的箱子保留原顺序，仅移除已不可用的定义；重置后采用新名单。
    if candidates is None:
        candidates, _ = configured_pool(tx, catalog, "box")
    box = tx.snapshot(user, "box")
    if box is None or not candidates:
        return candidates, False
    valid = set(pool_ids(catalog))
    return [key for key in box if key in valid], True


def apply_stock_settings(transaction, user, unit, catalog):
    """项目约定。按序号选择首个可觉醒的据点同款，自动觉醒免手续费，无目标则保留新卡。"""
    char, serial = unit["char_id"], unit["serial_no"]
    sell, awaken = transaction.character_settings(user, char) or (False, False)
    if not sell and (not awaken or char in grace.FOX_IDS):
        return
    if sell:
        price, bonus = stock_actions._sale_price(transaction, user, (char, serial), unit)
        wallet.change(transaction, user, money=price, anitama=bonus)
    else:
        rules = character_synthesis.load_rules(transaction)
        for target in transaction.earlier_stock_instances(user, char, serial):
            if (not synthesis.same_form(target, unit)
                    or target["awake_param"]["lv"] >= rules["awakening_max_level"]):
                continue
            updated, _ = synthesis.calculate(target, [unit], "awake", rules, None,
                                              capability=transaction.grace_capability(char, shared=True),
                                              campaign_active=False)
            character_definitions.project_awake_model(updated["awake_param"], catalog[char])
            updated["skill"] = puzzle_rules.active_skills(unit["param"], updated["awake_param"]["lv"])
            transaction.update_character(user, char, target["serial_no"],
                                            character_inventory.encode_character(updated))
            break
        else:
            return
    transaction.delete_character(user, char, serial)
    unit["auto_sell_awake_ret"] = True


def _replay_draw(transaction, previous, count, catalog):
    if previous[0] != count:
        raise RequestConflict("request id reused")
    if catalog:
        rules = definitions.awakening_rules(definitions.shared(transaction))
        for unit in previous[1]:
            puzzle_rules.project_awakening(unit["param"], rules)
    return previous[1]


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


def _charge_draw(tx, user, kind, count, now):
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


def draw(db, user_id, count, request_id=None, *, catalog,
         mode="friend", target=None, group=1, area=None, level=None):
    _validate_draw(user_id, count, request_id)
    if mode == "campaign":
        if group not in CAMPAIGN or not published_pool(CAMPAIGN[group][0]):
            raise LookupError("campaign unavailable")
        kind, count = CAMPAIGN[group]
    elif mode in ("friend", "boss") or mode in TICKETS:
        kind = mode
    else:
        raise ValueError("unknown draw")
    if mode != "friend" and request_id is not None:
        prefix = "campaign" if kind == "box" else kind
        request_id = f"{prefix}:{request_id}"

    with core.transaction(db, GachaTransaction) as transaction:
        return _draw(transaction, user_id, count, request_id, catalog, mode, target, kind,
                     area=area, level=level)


@dataclass(frozen=True)
class DrawResult:
    units: list
    target: int | None = None
    bonus: dict | None = None


def draw_stepup(db, user, group, request, catalog):
    _validate_draw(user, 1, request)
    kind = step_kind(group)
    with core.transaction(db, GachaTransaction) as transaction:
        key = None if request is None else f"{kind}:{request}"
        return _stepup_result(transaction, user, kind, key, catalog)


def _stepup_result(tx, user, kind, request, catalog, receipt=None):
    """One transaction covers the character, step counter and key."""
    from game import gifts

    if not tx.save_exists(user):
        raise LookupError("missing save")
    before = tx.value(user, kind)
    units = _draw(tx, user, 1, request, catalog, "stepup", None, kind,
                  receipt=receipt)
    slot = "stepup.bonus." + request if request else None
    if tx.value(user, kind) == before:
        # A replay must show the key earned then, even after later steps.
        bonus = tx.snapshot(user, slot)
        if not bonus:
            raise LookupError("missing step-up reward")
    else:
        key = STEP_KEYS[before % len(STEP_KEYS)]
        award = gifts.grant_item(tx, user, key, 1)
        bonus = dict(type=0, id=key, name=award["use_item_name"], iconId=award["use_item_icon"],
                     num=award["use_item_num"])
        if slot:
            tx.store(user, slot, bonus)
    return DrawResult(units, bonus=bonus)


def fulfill_order(db, user, product, receipt, catalog, *, step_group=None):
    """Read the order once under the same lock as replay and inventory writes."""
    from game import orders
    if product not in ("boss_gacha", "stepup_gacha", "gacha"):
        raise LookupError("unknown draw product")
    with core.transaction(db, GachaTransaction) as transaction:
        if not transaction.save_exists(user):
            raise LookupError("missing save")
        order = orders.lookup(transaction, user, receipt, product)
        if not order:
            raise LookupError("unknown draw receipt")
        if not catalog:
            raise LookupError("unavailable pool")
        sale, count, target = order
        _validate_draw(user, count, None)
        if product == "stepup_gacha":
            if sale != target or count != 1 or step_group != target:
                raise LookupError("invalid step-up order")
            return _stepup_result(transaction, user, step_kind(sale), orders.BILL + receipt, catalog, receipt)
        if product == "gacha":
            if sale not in BILL_TABS or count != BILL_TABS[sale][1] or target != 1:
                raise LookupError("invalid draw order")
            kind = BILL_TABS[sale][0]
            units = _draw(transaction, user, count, orders.BILL + receipt, catalog,
                          kind, None, kind, receipt=receipt)
            return DrawResult(units)
        if count != 1 or sale <= 0:
            raise LookupError("invalid boss order")
        units = _draw(transaction, user, count, orders.BILL + receipt, catalog, "boss", target,
                      "boss", sale=sale, receipt=receipt)
        return DrawResult(units, target=target)


def _draw(transaction, user_id, count, request_id, catalog, mode, target, kind, *,
          sale=None, receipt=None, area=None, level=None):
    if request_id is not None:
        previous = transaction.previous_draw(user_id, request_id)
        if previous is not None:
            if mode == "boss" and sale is None and transaction.value(user_id, request_id) != target:
                raise RequestConflict("Boss target changed")
            return _replay_draw(transaction, previous, count, catalog)
    now = server_clock.unix_seconds()
    if kind == "box":
        kind = active_panel_kind(database.gacha.read_configs(transaction), now)
    pool, configured, capture = [], None, None
    if mode == "boss":
        # Boss grants can exceed storage. The client checks overflow on
        # battle entry, independently of this panel's configured stock.
        price, _, pool, configured = boss_pool(transaction, catalog, target, now)
        capture = capture_for(transaction, user_id, target, area, level=level, receipt=receipt)
        if capture and receipt is None and level is None:
            raise BossUnavailable("Missing capture level")
        if capture and boss_free(transaction, user_id, target):
            price = 0
        if count != 1 or bool(price) != (sale is not None):
            raise BossUnavailable("Boss payment route mismatch")
        if sale is not None and sale != price:
            raise BossUnavailable("Boss price changed")
    elif not kind or not draw_pools.is_open(draw_pools.config(transaction, kind), now):
        raise LookupError("outside draw period")
    save = transaction.starter_character(user_id)
    if save is None:
        raise LookupError("save not found")
    char_id = save[0]
    if not is_client_int(char_id):
        raise ValueError("invalid starter character id")
    if mode != "boss":
        if kind == "box":
            pool, opened = box_pool(transaction, catalog, user_id)
        else:
            pool, configured = configured_pool(transaction, catalog, kind)
    if not pool:
        raise LookupError("empty character pool")
    if mode != "boss" and stock_blocked(transaction, user_id):
        raise LookupError("character stock over limit")
    if mode != "boss" and receipt is None:
        _charge_draw(transaction, user_id, kind, count, now)
    if mode == "stepup":
        if not pool or count != 1:
            raise LookupError("draw unavailable")
        if counters.add(transaction, user_id, kind, 1) % len(STEP_KEYS) == 0:
            pool = guaranteed_pool(catalog, kind, pool)
    if kind == "box":
        box = pool if opened else random.sample(pool, min(10, len(pool)))
        if count > len(box):
            raise LookupError("insufficient box contents")
        picks = [box.pop() for _ in range(count)]
        transaction.store(user_id, kind, box)
    elif configured is not None:
        # mypage_msg.txt 274, 307 and 315. The receipt records the requested
        # size, while the result includes the additional roll on both ten-pulls.
        size = 3 if kind == "sengoku" else count
        picks = random.choices(pool, weights=[configured[key] for key in pool], k=size)
        if kind in ("rare_10", "sengoku10"):
            bonus_pool = pool
            if kind == "rare_10" and not any(catalog[key]["star_level"] == 5 for key in picks):
                bonus_pool = guaranteed_pool(catalog, kind, pool)
            picks.extend(random.choices(bonus_pool, weights=[configured[key] for key in bonus_pool], k=1))
    else:
        picks = random.choices(pool, k=count)

    results = []
    for char_id in picks:
        captured_level = capture["level"] if capture and target == char_id else None
        # 自动出售或觉醒会消耗库存，下一张需重新读取数量与序号。
        unit = character_inventory.GrantBatch(transaction, user_id, catalog).grant(char_id, level=captured_level)
        # MyPageCommonDarumaResult.Obj.SetChara consumes this flag for each new card.
        if mode != "boss":
            apply_stock_settings(transaction, user_id, unit, catalog)
        results.append(unit)
    if mode == "boss" and sale is None and request_id:
        counters.put(transaction, user_id, request_id, target)
    if capture:
        # MyPageBossGet asks for the same offer again on a miss. Only
        # the first direct draw is free. A paid retry needs its own receipt.
        if target in picks:
            transaction.store(user_id, "battle.capture", None)
        elif receipt is not None:
            capture.pop("order", None)
            transaction.store(user_id, "battle.capture", capture)
        counters.put(transaction, user_id, f"boss.draw.{target}", 1)
    transaction.record_draw(user_id, request_id, count,
                            [character_inventory.encode_character(unit) for unit in results])
    return results
