"""多类型抽取测试兼容实现，规则和概率均不代表原版服务。"""

import random

import character_inventory
import character_definitions
import database.gacha
import numeric_rules
import puzzle_rules
import server_clock
from domain.gacha import RequestConflict, allocate_serials, validate_draw

MAX_INVENTORY = character_inventory.MAX_INT
STEPUP_TICKET = 3  # The test pool accepts UserItemType.RARE_GACHA.


# v63000 EGachaId 与 GACHA_TYPE 分属不同线路。批量数量及消耗为测试兼容规则。
CAMPAIGN = {
    1: ("box", 1), 32: ("box", 1), 999996: ("box", 10),
    16: ("gold", 1), 999999: ("gold", 10),
    17: ("silver", 1), 999998: ("silver", 10),
    24: ("black", 1), 999997: ("black", 10), 25: ("wonder", 1),
    33: ("limited_friend", 1), 999995: ("limited_friend", 10),
}
# 页签、每次发放数量、可替代订单的道具。
BILL_TABS = {3: ("rare", 1, 3), 5: ("rare_10", 10, 4), 26: ("absolute", 1, None),
             28: ("sengoku", 1, 24), 30: ("sengoku10", 10, 29)}
TICKETS = {kind: item for kind, _, item in BILL_TABS.values() if item}
TAB_ORDER = -2
STEPS = dict(enumerate(database.gacha.STEP_KINDS, 1))


class MissingTicket(LookupError):
    pass


def validate_stepup(data, *, use_item):
    group, real = data.get("gacha_id"), data.get("real_gacha_id")
    if type(group) is not int or type(real) is not int or group != real or group not in STEPS:
        raise LookupError("unknown step-up pool")
    if data.get("isUseItem", use_item) is not use_item or data.get("select_stepup", True) is not True:
        raise LookupError("inconsistent step-up request")


def order_pool(mode, sale, quantity):
    if mode == "boss_gacha":
        return "boss", 1
    if mode == "stepup_gacha":
        return STEPS[sale], 1
    if sale == 1:
        return "paid", quantity
    if sale not in BILL_TABS:
        raise LookupError("unknown draw order")
    kind, count, _ = BILL_TABS[sale]
    if quantity not in (1, count):
        raise LookupError("invalid tab quantity")
    return kind, count


def initialize(db):
    database.gacha.initialize_gacha(db)


def parameters(db, configs=None, now=None):
    # 参数接口按玩家状态、可用定义和开放时间补全页签。
    unavailable = {
        "num": 0, "title": "利用不可", "txt": "未対応",
        "defCost": 1, "nowCost": 1, "campaignTimer": 0,
        "pictureName": "", "start_date": 0, "end_date": 0, "numExec": 0,
    }
    configs = configs or database.gacha.configs(db)
    now = server_clock.unix_seconds() if now is None else now
    config = configs["friend"]
    friend = {
        **unavailable, "title": config.title, "txt": config.description if config.is_open(now) else "休止中",
        "start_date": config.starts_at or 0, "end_date": config.ends_at or 0,
        "numExec": int(config.is_open(now)),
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
        "gachaPossible": any(c.is_open(now) for c in configs.values()),
    }


def draw_catalog(server):
    """Keep starter/owned definitions available for projection even if art is missing."""
    catalog = getattr(server, "character_catalog", None)
    models = getattr(getattr(server, "resource_catalog", None), "complete_models", None)
    if models is None or not catalog:
        return catalog
    return {key: row if row.get("model_id") in models else dict(row, resource_only=True)
            for key, row in catalog.items()}


def pool_ids(catalog):
    return [key for key, row in (catalog or {}).items()
            if key > 0 and not row.get("resource_only") and row.get("model_id", 0) > 0
            and "param" in row and "awake_param" in row]


def eligible_ids(catalog, kind):
    keys = pool_ids(catalog)
    if kind in database.gacha.STEP_KINDS:
        return [key for key in keys if catalog[key]["param"]["rarity_id"] > 0]
    return keys


def configured_pool(tx, catalog, kind):
    """测试兼容规则。面板、订单及发放共用资格筛选，不改变其他玩法的候选集。"""
    configured = tx.draw_weights(kind)
    if not configured:
        return [], {}
    keys = [key for key in eligible_ids(catalog, kind) if key in configured]
    if kind in database.gacha.STEP_KINDS:
        keys = sorted(keys, key=lambda key: (-catalog[key]["param"]["rarity_id"], key))[:5]
    return keys, configured


def box_pool(tx, catalog, user):
    # 已开启的箱子保留原顺序，仅移除已不可用的定义；重置后采用新方案。
    candidates, _ = configured_pool(tx, catalog, "box")
    box = tx.snapshot(user, "box")
    if box is None or not candidates:
        return candidates, False
    valid = set(pool_ids(catalog))
    return [key for key in box if key in valid], True


def grant_unit(transaction, user, catalog, char, *, level=None):
    """Resolve a server-selected definition and persist one copy in the caller's transaction."""
    row = (catalog or {}).get(char)
    if not row or row.get("resource_only") or row.get("model_id", 0) <= 0:
        raise LookupError("unavailable character")
    total, previous = transaction.inventory_capacity(user, char)
    serial = allocate_serials(total, previous if previous is not None else -1, 1, MAX_INVENTORY)[0]
    db = transaction.definition_connection()
    unit = character_definitions.stock_character(catalog, char, serial, db=db)
    if level is not None:
        unit["exp"] = numeric_rules.character_cumulative_experience_for_level(
            level, numeric_rules.load_character_progression(db), unit["param"]["em_maxlv"])
        unit["lv"] = level
    unit["is_first"] = previous is None
    data = character_inventory._encode_character(unit)
    transaction.add_character(user, char, serial, data)
    return character_inventory.project_grace_capability(unit, transaction.grace_capability(char))


def _replay_draw(previous, count, mode, target, catalog):
    if previous[0] != count or (mode == "boss" and previous[1][0]["char_id"] != target):
        raise RequestConflict("request id reused")
    if catalog:
        for unit in previous[1]:
            puzzle_rules.project_awakening(unit["param"])
    return previous[1]


def _boss_pool(pool, target, receipt, progress, user_id):
    if target not in pool:
        raise LookupError("unavailable target")
    if not receipt:
        balance = progress.value(user_id, "friend")
        if balance < 30:
            raise LookupError("insufficient friend points")
        progress.put(user_id, "friend", balance-30)
    pool = [target]
    return pool


def draw(db, user_id, count, request_id=None, *, catalog=None, random_pool=False,
         mode="friend", target=None, receipt=None, group=1):
    """Draw from visible definitions when enabled, retaining starter-only fixture support."""
    validate_draw(user_id, count, request_id)
    if receipt:
        request_id = "bill:" + receipt
    elif mode == "campaign":
        kind, count = CAMPAIGN[group]
    elif mode == "stepup":
        kind = STEPS[group]
    elif mode in ("friend", "boss") or mode in TICKETS:
        kind = mode
    else:
        raise ValueError("unknown draw")
    if not receipt and mode != "friend" and request_id is not None:
        prefix = "campaign" if kind == "box" else kind
        request_id = f"{prefix}:{request_id}"

    with database.gacha.gacha_transaction(db) as transaction:
        if receipt:
            product = "gacha" if mode == "campaign" else mode + "_gacha"
            order = transaction.progress.lookup(user_id, receipt, product)
            if not order or order[1:] != (count, target):
                raise LookupError("unmatched draw order")
            # 历史普通订单曾接受任意 sale。仅新页签订单使用专用 sub 标识。
            if product == "gacha" and target != TAB_ORDER:
                kind = "paid"
            else:
                kind, count = order_pool(product, order[0], count)
        if request_id is not None:
            previous = transaction.previous_draw(user_id, request_id)
            if previous is not None:
                return _replay_draw(previous, count, mode, target, catalog)
        if not transaction.progress.draw_config(kind).is_open(server_clock.unix_seconds()):
            raise LookupError("outside draw period")
        save = transaction.starter_character(user_id)
        if save is None:
            raise LookupError("save not found")
        char_id = save[0]
        if not character_inventory._integer(char_id):
            raise ValueError("invalid starter character id")
        if not random_pool:
            if char_id not in transaction.progress.draw_weights(kind):
                raise LookupError("starter outside draw pool")
            source = transaction.first_owned_character(user_id, char_id)
            if source is None:
                raise LookupError("starter character not owned")
            original = character_inventory._project_character(
                source[1], char_id, source[0], catalog, None, None, None, "gacha.starter")
            character_inventory._encode_character(original)
            if original["char_id"] != char_id or original["serial_no"] != source[0]:
                raise ValueError("inconsistent character instance")

        pool, configured = [], None
        if random_pool:
            if kind == "box":
                pool, opened = box_pool(transaction.progress, catalog, user_id)
            else:
                pool, configured = configured_pool(transaction.progress, catalog, kind)
        if random_pool and not pool:
            raise LookupError("empty character pool")
        progress = transaction.progress
        if not receipt and (kind in TICKETS or mode == "stepup"):
            item = TICKETS.get(kind, STEPUP_TICKET)
            if not progress.item_count(user_id, item) or progress.consume(user_id, item, 1) != item:
                raise MissingTicket("missing draw ticket")
        if mode in ("stepup", "boss"):
            if not pool or count != 1:
                raise LookupError("draw unavailable")
            if mode == "boss":
                pool = _boss_pool(pool, target, receipt, progress, user_id)
            elif progress.add(user_id, kind, 1) % 3 == 0:
                best = max(catalog[k]["param"]["rarity_id"] for k in pool)
                pool = [k for k in pool if catalog[k]["param"]["rarity_id"] == best]
        if kind == "box":
            if not random_pool:
                raise LookupError("campaign requires a pool")
            box = pool if opened else random.sample(pool, min(10, len(pool)))
            if count > len(box):
                raise LookupError("insufficient box contents")
            picks = [box.pop() for _ in range(count)]
            progress.store(user_id, "box", box)
        elif configured is not None and mode != "boss":
            picks = random.choices(pool, weights=[configured[key] for key in pool], k=count)
        else:
            picks = random.choices(pool, k=count) if pool else [char_id] * count

        results = []
        for char_id in picks:
            if catalog:
                results.append(grant_unit(transaction, user_id, catalog, char_id))
                continue
            total, last_serial = transaction.inventory_capacity(user_id, char_id)
            serial_no = allocate_serials(total, last_serial if last_serial is not None else -1,
                                         1, MAX_INVENTORY)[0]
            character = {
                "char_id": char_id, "serial_no": serial_no, "lv": 1, "exp": 0,
                "param": original["param"], "awake_param": {}, "grace": [], "skill": [],
                "new_flag": True,
            }
            data = character_inventory._encode_character(character)
            transaction.add_character(user_id, char_id, serial_no, data)
            results.append(data)
        transaction.record_draw(user_id, request_id, count,
                                [character_inventory._encode_character(unit) for unit in results])
        return results


def response(mode, units):
    if mode == "boss":
        return dict(get_chara=units[0], first_flag=units[0]["is_first"], boss_get=True)
    result = {"chara_array": units, "first_flag": [int(unit["is_first"]) for unit in units],
              "getItemParam": None, "getItemNum": 0, "daruma_type": [], "contents_array": []}
    if mode == "stepup":
        return dict(gacha_result=result, item_list=[], add_money=0, add_anitama=0, elected=True)
    return result
