"""指南 0.30 的腹時計按日重置。UTC 日界、降幅、增量及奖励为项目规则。"""

from math import ceil

from database import core, restaurant as store
from database.restaurant import RestaurantTransaction
from game import counters, numeric_rules, server_clock, wallet
from game.domain.formation import LEADER_SLOT
from game.domain.numeric_rules import MAX_CLIENT_INT as MAX_INT, single_precision


VISIT_FIELDS = ("meal.leader", "meal.serial", "meal.inside")
MEAL_FIELDS = ("meal.day", "meal.decay_through", "meal.paid", *VISIT_FIELDS)
ODANGO_PRICE = 50_000_000
DAILY_DECAY = 0.2
FULL_REWARD_COST = 0.2
# MyPageRestaurantTop.UpdateRestaurantItemIcon 0x63BC00，按按钮枚举映射 UserItem.item_id。
FOOD_ITEMS = {1: 51, 2: 52, 3: 53, 4: 54}
GAUGE_FIELDS = ("gauge_red_white_limit", "gauge_red_limit", "gauge_orange_limit",
                "gauge_yellow_limit", "gauge_white_limit", "gauge_black_limit")


class InsufficientMoney(LookupError):
    pass


class InsufficientItems(LookupError):
    pass


class AlreadyFull(LookupError):
    pass


class InvalidMealRules(ValueError):
    pass


def leader_change(tx, user, table, slots):
    # 指南 0.30。第一队总大将变更时重置饱腹度和进店资格，保留当天领奖记录。
    if table != LEADER_SLOT[0]:
        return
    leader = slots[LEADER_SLOT[1]] if slots else None
    current = (leader["id"], leader["sn"]) if leader else (None, None)
    previous = store.formation_slot(tx, user, *LEADER_SLOT)
    if previous != current:
        store.set_fullness(tx, user, 0)
    if previous != current or not leader:
        store.clear_metrics(tx, user, VISIT_FIELDS)


def _meal_value(tx, user, key):
    # 已锁定本人存档。快照读取避免首次进店时不同玩家争抢同一索引间隙。
    return tx.read_only().value(user, key, -1)


def _valid_fullness(rate):
    return type(rate) in (int, float) and 0 <= rate <= 1


def save_fullness(tx, user, rate):
    if not _valid_fullness(rate):
        raise core.StorageConflict("invalid restaurant fullness")
    tx.update_restaurant_fullness(user, rate)


def edit_saved_state(tx, user, rate, countdown, *, fullness_changed):
    if not _valid_fullness(rate):
        raise ValueError("invalid restaurant fullness")
    tx.edit_state(user, rate, countdown)
    if fullness_changed:
        # 用户指定今天的有效值。只结清旧衰减，不模拟进店或修改领奖资格。
        counters.put(tx, user, "meal.decay_through", server_clock.unix_seconds() // 86400)


def _fullness(tx, user, rate, day):
    # 首页只结算到昨天，进出饭屋或喂食才重置今天的腹時計。
    previous = max(_meal_value(tx, user, "meal.day"), _meal_value(tx, user, "meal.decay_through"))
    if previous < 0 or previous >= day - 1:
        return rate, 0.0
    reduced = min(rate, round((day - previous - 1) * DAILY_DECAY, 6))
    return round(rate - reduced, 6), reduced


def _settle_decay(tx, user, rate, day):
    current, reduced = _fullness(tx, user, rate, day)
    if reduced:
        save_fullness(tx, user, current)
    return current, reduced


def _claim_full_reward(tx, user, rate, day):
    if rate < 1 or _meal_value(tx, user, "meal.paid") >= day:
        return rate, None
    try:
        wallet.change(tx, user, anitama=1)
    except OverflowError:
        return rate, None
    counters.put(tx, user, "meal.paid", day)
    reward = dict(name="あに玉", num=1, icon_id=183, isAnitama=True)
    return round(rate - FULL_REWARD_COST, 6), reward


def _bonus_limits(param):
    # 用户指定满腹上限取定义最大值的 5%，客户端再按饱腹率计算。
    limits = {}
    for key, field in (("hp_max", "em_hpmax"), ("attack_max", "em_atmax"),
                       ("recovery_max", "em_remax")):
        value = param.get(field) if isinstance(param, dict) else None
        if type(value) is not int or value < 0 or value // 20 > MAX_INT:
            raise ValueError("invalid restaurant bonus definition")
        limits[key] = value // 20
    return limits


def _bonus(param, rate):
    # v63000 0x63B2F8–0x63B344 使用单精度乘法并向上取整。
    rate = single_precision(rate)
    return {key: ceil(single_precision(rate * single_precision(limit)))
            for key, limit in _bonus_limits(param).items()}


# 饭屋以第一队总大将为准。加成只写出战副本，避免长期改变库存属性。
def apply_battle_bonus(tx, user, tables, slots):
    """仅修改本次出战的副本参数，跨队按同一实例匹配，不重置腹時計。"""
    first = next((t["charaList"] for t in tables if t["tbl_id"] == LEADER_SLOT[0]), None)
    state = tx.state(user)
    if not first or first[LEADER_SLOT[1]]["char_id"] == -1 or not state or not state[0]:
        return
    rate, _ = _fullness(tx, user, state[0], server_clock.unix_seconds() // 86400)
    for unit in slots:
        if (unit["char_id"], unit["serial_no"]) == (first[LEADER_SLOT[1]]["char_id"], first[LEADER_SLOT[1]]["serial_no"]):
            param = unit["param"]
            bonus = _bonus(param, rate)
            for prefix, key in (("em_hp", "hp_max"), ("em_at", "attack_max"), ("em_re", "recovery_max")):
                for suffix in ("mini", "max"):
                    field = prefix + suffix
                    param[field] = min(MAX_INT, param[field] + bonus[key])


def details(db, user_id, character_catalog):
    rules = numeric_rules.load_economy_rewards(db)["restaurant"]
    with core.transaction(db, RestaurantTransaction) as tx:
        if not tx.save_exists(user_id):
            return None
        row = tx.restaurant_details(user_id, LEADER_SLOT)
        if row is None:
            return None
        char_id, serial, rate = row
        character = character_catalog.get(char_id) if character_catalog is not None else None
        if character is None:
            raise LookupError("restaurant character data unavailable")
        if (not isinstance(character, dict) or not isinstance(character.get("name"), str)
                or not character["name"] or type(character.get("model_id")) is not int
                or not 0 < character["model_id"] <= MAX_INT):
            raise ValueError("invalid restaurant character data")
        limits = _bonus_limits(character.get("param"))
        day = server_clock.unix_seconds() // 86400
        settled, _ = _settle_decay(tx, user_id, rate, day)
        counters.put(tx, user_id, "meal.day", day)
        current, reward = _claim_full_reward(tx, user_id, settled, day)
        if reward:
            save_fullness(tx, user_id, current)
        counters.put(tx, user_id, "meal.leader", char_id)
        counters.put(tx, user_id, "meal.serial", serial)
        counters.put(tx, user_id, "meal.inside", 1)
        # 0x63ABD8 只有本次发奖才走弹窗，随后 0x63AC38 从显示值扣除奖励消耗。
        return {
            "manpuku_rate": float(settled),
            "model_id": character["model_id"], "chara_name": character["name"],
            **dict(zip(GAUGE_FIELDS, rules["gauge_thresholds"], strict=True)),
            "odango_price": ODANGO_PRICE,
            "is_reward_get": reward is not None, "is_reduce_gauge": reward is not None,
            "reduce_gauge_rate": FULL_REWARD_COST if reward else 0.0,
            "reward": reward, "add_param": limits,
        }


def _saved_visit(tx, user):
    if not tx.save_exists(user):
        return None
    row = tx.restaurant_details(user, LEADER_SLOT)
    if (row is None or row[0] != _meal_value(tx, user, "meal.leader")
            or row[1] != _meal_value(tx, user, "meal.serial")):
        return None
    return row[2], _meal_value(tx, user, "meal.inside")


def give(db, user_id, osyokuji_type):
    if type(osyokuji_type) is not int or not 0 <= osyokuji_type <= 4:
        raise ValueError("invalid restaurant meal")
    try:
        gain = numeric_rules.load_economy_rewards(db)["restaurant"]["fullness_gains"][osyokuji_type]
    except (ValueError, LookupError) as error:
        raise InvalidMealRules("invalid restaurant configuration") from error
    if gain <= 0:
        raise InvalidMealRules("missing restaurant fullness gain")
    with core.transaction(db, RestaurantTransaction) as tx:
        visit = _saved_visit(tx, user_id)
        if visit is None or visit[1] != 1:
            return None
        day = server_clock.unix_seconds() // 86400
        current, _ = _fullness(tx, user_id, visit[0], day)
        if current >= 1:
            raise AlreadyFull("restaurant already full")
        if osyokuji_type == 0:
            if not tx.spend_money(user_id, ODANGO_PRICE):
                raise InsufficientMoney("insufficient restaurant money")
        elif not tx.decrement_item(user_id, FOOD_ITEMS[osyokuji_type], 1):
            raise InsufficientItems("insufficient restaurant items")
        rate = min(1.0, round(current + gain, 6))
        counters.put(tx, user_id, "meal.day", day)
        rate, reward = _claim_full_reward(tx, user_id, rate, day)
        save_fullness(tx, user_id, rate)
        # 073 的目标值直接写入饱腹条，不走 072 的扣减动画。
        return {"manpuku_rate": rate, "osyokujiType": osyokuji_type, "reward": reward}


def _server_date(now):
    if now is None:
        now = server_clock.utc_now()
    # 与客户端当天倒计时使用同一日历，避免本机时区改变服务日期。
    return server_clock.format_utc(now, "%Y-%m-%d %H:%M:%S")


# 跨日减饱腹时先保存新值，再把旧值和减少量交给客户端做动画。重试不重复扣减。
def home(db, user_id, is_realtime_countdown_end, *, now=None):
    if type(is_realtime_countdown_end) is not bool:
        raise ValueError("invalid restaurant countdown flag")
    with core.transaction(db, RestaurantTransaction) as transaction:
        if not transaction.save_exists(user_id) or transaction.restaurant_fullness(user_id, LEADER_SLOT) is None:
            return None
        if now is None:
            now = server_clock.utc_now()
        server_date = _server_date(now)
        rate = transaction.record_restaurant_home(user_id, server_date, int(is_realtime_countdown_end))
        day = int(now.timestamp()) // 86400
        current, reduced = _settle_decay(transaction, user_id, rate, day)
        countdown = current > 0 and _meal_value(transaction, user_id, "meal.day") < day
        if (countdown or reduced) and _meal_value(transaction, user_id, "meal.decay_through") < day - 1:
            counters.put(transaction, user_id, "meal.decay_through", day - 1)
        # MyPageHomeMenuTop 0x5A05B4–0x5A05D4 自行从原值减去本次降幅。
        return {
            "is_reduce_gauge": bool(reduced),
            "is_count_down": countdown,
            "is_event": False,
            "reduce_gauge_rate": reduced,
            "manpuku_rate": float(rate),
            "server_date": server_date,
        }


def exit_restaurant(db, user_id, *, now=None):
    with core.transaction(db, RestaurantTransaction) as tx:
        visit = _saved_visit(tx, user_id)
        if visit is None:
            return None
        rate, inside = visit
        if inside == 0:
            return {}
        if inside != 1:
            return None
        if now is None:
            now = server_clock.utc_now()
        tx.record_restaurant_exit(user_id, _server_date(now))
        day = int(now.timestamp()) // 86400
        _settle_decay(tx, user_id, rate, day)
        counters.put(tx, user_id, "meal.day", day)
        counters.put(tx, user_id, "meal.inside", 0)
        return {}
