"""免费好友抽取模拟，规则和概率均不代表原版服务。"""

import random

import character_inventory
import character_definitions
import database.gacha
from domain.gacha import RequestConflict, allocate_serials, validate_draw

MAX_INVENTORY = character_inventory.MAX_INT


def initialize(db):
    database.gacha.initialize_gacha(db)


def parameters(db):
    # 只有好友抽取可用；其余面板占位不表示存在原版卡池。
    unavailable = {
        "num": 0, "title": "ローカル：利用不可", "txt": "未対応",
        "defCost": 1, "nowCost": 1, "campaignTimer": 0,
        "pictureName": "", "start_date": 0, "end_date": 0, "numExec": 1,
    }
    config = database.gacha.gacha_config(db)
    if config is None:
        raise LookupError("local gacha configuration unavailable")
    friend = {
        **unavailable, "title": config[1],
        "txt": "図鑑掲載の武将から均等抽選" if config[2] == "所持済み初期キャラのコピー" else config[2],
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


def draw(db, user_id, count, request_id=None, *, catalog=None, random_pool=False):
    """Draw from visible definitions when enabled, retaining starter-only fixture support."""
    validate_draw(user_id, count, request_id)

    with database.gacha.gacha_transaction(db) as transaction:
        if request_id is not None:
            previous = transaction.previous_draw(user_id, request_id)
            if previous is not None:
                if previous[0] != count:
                    raise RequestConflict("local request id reused")
                return previous[1]
        config = transaction.config()
        if config is None:
            raise LookupError("local gacha configuration unavailable")
        if not config[0]:
            raise LookupError("local gacha is disabled")
        save = transaction.starter_character(user_id)
        if save is None:
            raise LookupError("save not found")
        char_id = save[0]
        if not character_inventory._integer(char_id):
            raise ValueError("invalid starter character id")
        source = transaction.first_owned_character(user_id, char_id)
        if source is None:
            raise LookupError("starter character not owned")
        original = source[1]
        if catalog is not None:
            original = character_inventory._project_character(
                original, char_id, source[0], catalog, None, None, None, "gacha.starter")
        character_inventory._encode_character(original)
        if original["char_id"] != char_id or original["serial_no"] != source[0]:
            raise ValueError("inconsistent character instance")

        pool = [key for key, row in (catalog or {}).items()
                if key > 0 and row.get("collection_visible", True) and row.get("model_id", 0) > 0
                and "param" in row and "awake_param" in row] if random_pool else []
        if random_pool and not pool:
            raise LookupError("empty character pool")
        picks = random.choices(pool, k=count) if pool else [char_id] * count

        results = []
        for char_id in picks:
            total, last_serial = transaction.inventory_capacity(user_id, char_id)
            serial_no = allocate_serials(total, last_serial if last_serial is not None else -1,
                                         1, min(MAX_INVENTORY, config[3]))[0]
            character = character_definitions.stock_character(
                catalog, char_id, serial_no, db=transaction.definition_connection()) if catalog else {
                "char_id": char_id, "serial_no": serial_no, "lv": 1, "exp": 0,
                "param": original["param"], "awake_param": {}, "grace": [], "skill": [],
                "new_flag": True,
            }
            if random_pool:
                character["is_first"] = last_serial is None
            data = character_inventory._encode_character(character)
            transaction.add_character(user_id, char_id, serial_no, data)
            results.append(character_inventory.project_grace_capability(
                data, transaction.grace_capability(char_id)) if catalog else data)
        transaction.record_draw(user_id, request_id, count, results)
        return results
