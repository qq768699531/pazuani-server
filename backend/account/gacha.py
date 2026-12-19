"""多类型抽取测试兼容实现，规则和概率均不代表原版服务。"""

import random

import character_inventory
import character_definitions
import database.gacha
import numeric_rules
from domain.gacha import RequestConflict, allocate_serials, validate_draw

MAX_INVENTORY = character_inventory.MAX_INT
STEPUP_TICKET = 3  # The test pool accepts UserItemType.RARE_GACHA.


class MissingTicket(LookupError):
    pass


def validate_stepup(data, *, use_item):
    for field in ("gacha_id", "real_gacha_id"):
        if type(data.get(field)) is not int or data[field] != 1:
            raise LookupError("unknown step-up pool")
    if data.get("isUseItem", use_item) is not use_item or data.get("select_stepup", True) is not True:
        raise LookupError("inconsistent step-up request")


def initialize(db):
    database.gacha.initialize_gacha(db)


def parameters(db):
    # 阶梯与活动箱由参数接口按玩家状态补全。
    unavailable = {
        "num": 0, "title": "利用不可", "txt": "未対応",
        "defCost": 1, "nowCost": 1, "campaignTimer": 0,
        "pictureName": "", "start_date": 0, "end_date": 0, "numExec": 1,
    }
    config = database.gacha.gacha_config(db)
    if config is None:
        raise LookupError("gacha configuration unavailable")
    friend = {
        **unavailable, "title": "無料テスト" if config[1] == "ローカル無料テスト" else config[1],
        "txt": "対象の武将から抽選" if config[2] == "所持済み初期キャラのコピー" else config[2],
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
        "gachaPossible": bool(config[0]),
    }


def draw_catalog(server):
    """Keep starter/owned definitions available for projection even if art is missing."""
    catalog = getattr(server, "character_catalog", None)
    models = getattr(getattr(server, "resource_catalog", None), "complete_models", None)
    if models is None or not catalog:
        return catalog
    return {key: row if row.get("model_id") in models else dict(row, collection_visible=False)
            for key, row in catalog.items()}


def pool_ids(catalog):
    return [key for key, row in (catalog or {}).items()
            if key > 0 and not row.get("resource_only") and row.get("collection_visible", True) and row.get("model_id", 0) > 0
            and "param" in row and "awake_param" in row]


def eligible_ids(catalog, kind):
    keys = pool_ids(catalog)
    if kind == "stepup":
        return [key for key in keys if catalog[key]["param"]["rarity_id"] > 0]
    return keys


def configured_pool(tx, catalog, kind):
    """测试兼容规则。面板、订单及发放共用资格筛选，不改变其他玩法的候选集。"""
    keys = eligible_ids(catalog, kind)
    configured = tx.draw_weights(kind)
    if configured is not None:
        keys = [key for key in keys if key in configured]
    if kind == "stepup":
        keys = sorted(keys, key=lambda key: (-catalog[key]["param"]["rarity_id"], key))[:5]
    return keys, configured


def box_pool(tx, catalog, user):
    # 已开启的箱子保留原顺序，仅移除已不可用的定义；重置后采用新方案。
    box = tx.snapshot(user, "box")
    if box is None:
        return configured_pool(tx, catalog, "box")[0], False
    valid = set(pool_ids(catalog))
    return [key for key in box if key in valid], True


def grant_unit(transaction, user, catalog, char, *, level=None, capacity=None):
    """Resolve a server-selected definition and persist one copy in the caller's transaction."""
    row = (catalog or {}).get(char)
    if not row or row.get("resource_only") or not row.get("collection_visible", True) or row.get("model_id", 0) <= 0:
        raise LookupError("unavailable character")
    total, previous = transaction.inventory_capacity(user, char)
    if capacity is None:
        config = transaction.config()
        if config is None:
            raise LookupError("inventory capacity unavailable")
        capacity = config[3]
    serial = allocate_serials(total, previous if previous is not None else -1, 1,
                              min(MAX_INVENTORY, capacity))[0]
    db = transaction.definition_connection()
    unit = character_definitions.stock_character(catalog, char, serial, db=db)
    if level is not None:
        unit["exp"] = numeric_rules.character_cumulative_experience_for_level(
            level, numeric_rules.load_character_progression(db), unit["param"]["em_maxlv"])
        unit["lv"] = level
    unit["is_first"] = previous is None
    data = character_inventory._encode_character(unit)
    transaction.add_character(user, char, serial, data)
    return character_inventory.project_grace_capability(data, transaction.grace_capability(char))


def draw(db, user_id, count, request_id=None, *, catalog=None, random_pool=False,
         mode="friend", target=None, receipt=None):
    """Draw from visible definitions when enabled, retaining starter-only fixture support."""
    validate_draw(user_id, count, request_id)
    if mode not in ("friend", "campaign", "stepup", "boss"):
        raise ValueError("unknown draw")
    if receipt:
        request_id = "bill:" + receipt
    elif mode != "friend" and request_id is not None:
        request_id = f"{mode}:{request_id}"

    with database.gacha.gacha_transaction(db) as transaction:
        if receipt:
            product = "gacha" if mode == "campaign" else mode + "_gacha"
            order = transaction.progress.lookup(user_id, receipt, product)
            if not order or order[1:] != (count, target):
                raise LookupError("unmatched draw order")
        if request_id is not None:
            previous = transaction.previous_draw(user_id, request_id)
            if previous is not None:
                if previous[0] != count or (mode == "boss" and previous[1][0]["char_id"] != target):
                    raise RequestConflict("request id reused")
                return previous[1]
        config = transaction.config()
        if config is None:
            raise LookupError("gacha configuration unavailable")
        if not config[0]:
            raise LookupError("gacha is disabled")
        save = transaction.starter_character(user_id)
        if save is None:
            raise LookupError("save not found")
        char_id = save[0]
        if not character_inventory._integer(char_id):
            raise ValueError("invalid starter character id")
        if not random_pool:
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
            if mode == "campaign" and not receipt:
                pool, opened = box_pool(transaction.progress, catalog, user_id)
            else:
                kind = "paid" if mode == "campaign" else mode
                pool, configured = configured_pool(transaction.progress, catalog, kind)
        if random_pool and not pool:
            raise LookupError("empty character pool")
        if mode in ("stepup", "boss"):
            progress = transaction.progress
            if not pool or count != 1:
                raise LookupError("draw unavailable")
            if mode == "boss":
                if target not in pool:
                    raise LookupError("unavailable target")
                if not receipt:
                    balance = progress.value(user_id, "friend")
                    if balance < 30:
                        raise LookupError("insufficient friend points")
                    progress.put(user_id, "friend", balance-30)
                pool = [target]
            else:
                if not receipt and (not progress.item_count(user_id, STEPUP_TICKET)
                                    or progress.consume(user_id, STEPUP_TICKET, 1) != STEPUP_TICKET):
                    raise MissingTicket("no step-up ticket")
                if progress.add(user_id, "stepup", 1) % 3 == 0:
                    best = max(catalog[k]["param"]["rarity_id"] for k in pool)
                    pool = [k for k in pool if catalog[k]["param"]["rarity_id"] == best]
        if mode == "campaign" and not receipt:
            if not random_pool:
                raise LookupError("campaign requires a pool")
            progress = transaction.progress
            box = pool if opened else random.sample(pool, min(10, len(pool)))
            picks = [box.pop()]
            progress.store(user_id, "box", box)
        elif configured is not None and mode != "boss":
            picks = random.choices(pool, weights=[configured[key] for key in pool], k=count)
        else:
            picks = random.choices(pool, k=count) if pool else [char_id] * count

        results = []
        for char_id in picks:
            if catalog:
                results.append(grant_unit(transaction, user_id, catalog, char_id, capacity=config[3]))
                continue
            total, last_serial = transaction.inventory_capacity(user_id, char_id)
            serial_no = allocate_serials(total, last_serial if last_serial is not None else -1,
                                         1, min(MAX_INVENTORY, config[3]))[0]
            character = {
                "char_id": char_id, "serial_no": serial_no, "lv": 1, "exp": 0,
                "param": original["param"], "awake_param": {}, "grace": [], "skill": [],
                "new_flag": True,
            }
            data = character_inventory._encode_character(character)
            transaction.add_character(user_id, char_id, serial_no, data)
            results.append(data)
        transaction.record_draw(user_id, request_id, count, results)
        return results


def response(mode, units):
    if mode == "boss":
        return dict(get_chara=units[0], first_flag=units[0]["is_first"], boss_get=True)
    result = {"chara_array": units, "first_flag": [int(unit["is_first"]) for unit in units],
              "getItemParam": None, "getItemNum": 0, "daruma_type": [], "contents_array": []}
    if mode == "stepup":
        return dict(gacha_result=result, item_list=[], add_money=0, add_anitama=0, elected=True)
    return result
