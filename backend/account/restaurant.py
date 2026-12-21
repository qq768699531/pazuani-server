"""指南 0.30 的腹時計按日重置。UTC 日界、降幅、增量及奖励为项目规则。"""

import database
import database.restaurant
import server_clock
import wallet


ODANGO_PRICE = 50_000_000
DAILY_DECAY = 0.2
SAMPLE_REDUCTION = 0.2
SAMPLE_GAINS = (0.1, 0.2, 0.3, 0.4, 0.5)
SAMPLE_GAUGE_LIMITS = {
    "gauge_red_white_limit": 100, "gauge_red_limit": 80,
    "gauge_orange_limit": 60, "gauge_yellow_limit": 40,
    "gauge_white_limit": 20, "gauge_black_limit": 0,
}
MAX_INT = 2 ** 31 - 1


class InsufficientMoney(LookupError):
    pass


class InsufficientItems(LookupError):
    pass


class AlreadyFull(LookupError):
    pass


def _require_sample_rules(allow_sample_defaults):
    if type(allow_sample_defaults) is not bool:
        raise ValueError("invalid restaurant test mode")
    if not allow_sample_defaults:
        raise LookupError("restaurant rules unavailable outside restricted compatibility mode")


def _fullness(tx, user, rate, day):
    # 首页只结算到昨天，进出饭屋或喂食才重置今天的腹時計。
    previous = max(tx.value(user, "meal.day", -1), tx.value(user, "meal.decay_through", -1))
    if previous < 0 or previous >= day - 1:
        return rate, 0.0
    reduced = min(rate, round((day - previous - 1) * DAILY_DECAY, 6))
    return round(rate - reduced, 6), reduced


def _visit(tx, user, rate, day):
    current, reduced = _fullness(tx, user, rate, day)
    if reduced:
        tx.update_restaurant_fullness(user, current)
    tx.put(user, "meal.day", day)
    return current, reduced


def _claim_full_reward(tx, user, rate, day):
    if rate < 1 or tx.value(user, "meal.paid", -1) >= day:
        return rate, None
    wallet.change(tx, user, anitama=1)
    tx.put(user, "meal.paid", day)
    reward = dict(name="あに魂", num=1, icon_id=0, isAnitama=True)
    return round(rate - SAMPLE_REDUCTION, 6), reward


def _bonus(param, rate):
    # 每 20% 饱腹增加 1% 三围上限，原版倍率未确认。
    tier = int(rate * 100) // 20
    return {key: param.get(field, 0) * tier // 100 for key, field in (
        ("hp_max", "em_hpmax"), ("attack_max", "em_atmax"), ("recovery_max", "em_remax"))}


def apply_battle_bonus(tx, user, tables, slots):
    """仅修改本次出战的副本参数，跨队按同一实例匹配，不重置腹時計。"""
    first = next((t["charaList"] for t in tables if t["tbl_id"] == 0), None)
    state = tx.state(user)
    if not first or first[0]["char_id"] == -1 or not state or not state[0]:
        return
    rate, _ = _fullness(tx, user, state[0], server_clock.unix_seconds() // 86400)
    for unit in slots:
        if (unit["char_id"], unit["serial_no"]) == (first[0]["char_id"], first[0]["serial_no"]):
            param = unit["param"]
            bonus = _bonus(param, rate)
            for prefix, key in (("em_hp", "hp_max"), ("em_at", "attack_max"), ("em_re", "recovery_max")):
                for suffix in ("mini", "max"):
                    field = prefix + suffix
                    param[field] = min(MAX_INT, param[field] + bonus[key])


def details(db, user_id, character_catalog, *, allow_sample_defaults=False):
    _require_sample_rules(allow_sample_defaults)
    with database.restaurant.restaurant_transaction(db, write=True) as transaction:
        row = transaction.restaurant_details(user_id)
        if row is None:
            return None
        character = None if character_catalog is None else character_catalog.get(row[0])
        if character is None:
            raise LookupError("restaurant character data unavailable")
        if (not isinstance(character, dict)
                or not isinstance(character.get("name"), str) or not character["name"]
                or type(character.get("model_id")) is not int
                or not 0 < character["model_id"] <= MAX_INT):
            raise ValueError("invalid restaurant character data")
        day = server_clock.unix_seconds() // 86400
        rate, reduced = _visit(transaction, user_id, row[1], day)
        rate, reward = _claim_full_reward(transaction, user_id, rate, day)
        if reward:
            transaction.update_restaurant_fullness(user_id, rate)
            reduced = SAMPLE_REDUCTION
        bonus = _bonus(character.get("param", {}), rate)
        return {
            "manpuku_rate": rate,
            "model_id": character["model_id"], "chara_name": character["name"],
            **SAMPLE_GAUGE_LIMITS,
            "odango_price": ODANGO_PRICE,
            "is_reward_get": transaction.value(user_id, "meal.paid", -1) == day, "is_reduce_gauge": bool(reduced),
            "reduce_gauge_rate": reduced, "reward": reward,
            "add_param": bonus,
        }


def give(db, user_id, osyokuji_type, *, allow_sample_defaults=False):
    _require_sample_rules(allow_sample_defaults)
    if type(osyokuji_type) is not int or not 0 <= osyokuji_type <= 4:
        raise ValueError("invalid restaurant meal")
    with database.restaurant.restaurant_transaction(db, write=True) as transaction:
        row = transaction.restaurant_fullness(user_id)
        if row is None:
            return None
        day = server_clock.unix_seconds() // 86400
        current, _ = _fullness(transaction, user_id, row[0], day)
        if current >= 1:
            raise AlreadyFull("restaurant already full")
        if osyokuji_type == 0:
            changed = transaction.spend_money(user_id, ODANGO_PRICE)
            if not changed:
                raise InsufficientMoney("insufficient restaurant money")
        else:
            changed = transaction.consume_item(user_id, 50 + osyokuji_type)
            if not changed:
                raise InsufficientItems("insufficient restaurant items")
        rate = min(1.0, round(current + SAMPLE_GAINS[osyokuji_type], 6))
        transaction.put(user_id, "meal.day", day)
        rate, reward = _claim_full_reward(transaction, user_id, rate, day)
        transaction.update_restaurant_fullness(user_id, rate)
        return {"manpuku_rate": rate, "osyokujiType": osyokuji_type, "reward": reward}


def initialize(db):
    database.restaurant.initialize_restaurant(db)


def _server_date(now):
    if now is None:
        now = server_clock.utc_now()
    # 与客户端当天倒计时使用同一日历，避免本机时区改变服务日期。
    return server_clock.format_utc(now, "%Y-%m-%d %H:%M:%S")


def home(db, user_id, is_realtime_countdown_end, *, now=None):
    if type(is_realtime_countdown_end) is not bool:
        raise ValueError("invalid restaurant countdown flag")
    with database.restaurant.restaurant_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id) or transaction.restaurant_fullness(user_id) is None:
            return None
        if now is None:
            now = server_clock.utc_now()
        server_date = _server_date(now)
        rate = transaction.record_restaurant_home(user_id, server_date, int(is_realtime_countdown_end))
        day = int(now.timestamp()) // 86400
        current, reduced = _fullness(transaction, user_id, rate, day)
        if reduced:
            transaction.update_restaurant_fullness(user_id, current)
        countdown = current > 0 and transaction.value(user_id, "meal.day", -1) < day
        if (countdown or reduced) and transaction.value(user_id, "meal.decay_through", -1) < day - 1:
            transaction.put(user_id, "meal.decay_through", day - 1)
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
    now = now or server_clock.utc_now()
    server_date = _server_date(now)
    with database.restaurant.restaurant_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        transaction.record_restaurant_exit(user_id, server_date)
        rate = transaction.state(user_id)[0]
        _visit(transaction, user_id, rate, int(now.timestamp()) // 86400)
        return {}
