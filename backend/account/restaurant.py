"""餐厅每日减少 20% 饱食度，首次吃饱时结算当日奖励。"""

import database
import database.restaurant
import server_clock
import wallet


SAMPLE_ODANGO_PRICE = 100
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
    previous = tx.value(user, "meal.day", day)
    reduced = min(rate, max(0, day-previous) * 0.2)
    return round(rate-reduced, 6), round(reduced, 6)


def details(db, user_id, character_catalog, *, allow_sample_defaults=False):
    _require_sample_rules(allow_sample_defaults)
    with database.restaurant.restaurant_transaction(db) as transaction:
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
        rate, reduced = _fullness(transaction, user_id, row[1], day)
        return {
            "manpuku_rate": rate,
            "model_id": character["model_id"], "chara_name": character["name"],
            **SAMPLE_GAUGE_LIMITS,
            "odango_price": SAMPLE_ODANGO_PRICE,
            "is_reward_get": transaction.value(user_id, "meal.paid", -1) == day, "is_reduce_gauge": bool(reduced),
            "reduce_gauge_rate": reduced, "reward": None,
            "add_param": {"hp_max": 0, "attack_max": 0, "recovery_max": 0},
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
            changed = transaction.spend_money(user_id, SAMPLE_ODANGO_PRICE)
            if not changed:
                raise InsufficientMoney("insufficient restaurant money")
        else:
            changed = transaction.consume_item(user_id, 50 + osyokuji_type)
            if not changed:
                raise InsufficientItems("insufficient restaurant items")
        rate = min(1.0, round(current + SAMPLE_GAINS[osyokuji_type], 6))
        transaction.update_restaurant_fullness(user_id, rate)
        transaction.put(user_id, "meal.day", day)
        reward = None
        if rate == 1 and transaction.value(user_id, "meal.paid", -1) < day:
            wallet.change(transaction, user_id, anitama=1)
            transaction.put(user_id, "meal.paid", day)
            reward = dict(name="あに魂", num=1, icon_id=0, isAnitama=True)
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
    now = now or server_clock.utc_now()
    server_date = _server_date(now)
    with database.restaurant.restaurant_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        rate = transaction.record_restaurant_home(user_id, server_date, int(is_realtime_countdown_end))
        rate, reduced = _fullness(transaction, user_id, rate, int(now.timestamp()) // 86400)
        return {
            "is_reduce_gauge": bool(reduced),
            "is_count_down": rate > 0 and transaction.value(user_id, "meal.day") > 0,
            "is_event": False,
            "reduce_gauge_rate": reduced,
            "manpuku_rate": float(rate),
            "server_date": server_date,
        }


def exit_restaurant(db, user_id, *, now=None):
    server_date = _server_date(now)
    with database.restaurant.restaurant_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        transaction.record_restaurant_exit(user_id, server_date)
        return {}
