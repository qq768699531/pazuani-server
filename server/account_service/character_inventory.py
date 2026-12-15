"""自建角色库存和编队存储；授予数据、槽位规则和原服务规则尚未确认。"""

import json

import character_definitions
import character_detail
import commander_state
import database
import recovery


MAX_INT = 2 ** 31 - 1
FORMATION_SLOTS = 5


class InventoryConflict(LookupError):
    pass


def initialize(db):
    database.initialize_character_inventory(db)


def _integer(value):
    return type(value) is int and 0 <= value <= MAX_INT


def starter_inventory_initialized(db, user_id):
    with database.character_inventory_transaction(db) as transaction:
        return transaction.starter_inventory_initialized(user_id)


def _encode_character(character):
    if (not isinstance(character, dict) or not _integer(character.get("char_id"))
            or not _integer(character.get("serial_no"))
            or not _integer(character.get("lv")) or character["lv"] == 0
            or not _integer(character.get("exp"))
            or not isinstance(character.get("param"), dict)
            or character["param"].get("em_id") != character["char_id"]
            or type(character["param"].get("em_id")) is not int):
        raise ValueError("invalid character instance")
    try:
        data = json.dumps(character, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        json.loads(data)
    except (ValueError, TypeError, RecursionError):
        raise ValueError("invalid character instance") from None
    return data


def grant(db, user_id, character):
    """仅供服务内部授予已经准备好的实例，不提供客户端授予接口。"""
    data = _encode_character(character)
    with database.character_inventory_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        transaction.add_character(user_id, character["char_id"], character["serial_no"], data)
        transaction.commit()
        return True


def acquire_starter(db, user_id, selection, character, commander_rules, initial_wallet,
                    resource_rules, home_rules):
    """Create the save and acquire only its selected starter in one transaction."""
    if type(selection) is not int or selection not in (0, 1, 2):
        raise ValueError("invalid tutorial selection")
    data = _encode_character(character)
    with database.character_inventory_transaction(db, write=True) as transaction:
        if transaction.save_exists(user_id):
            if (transaction.starter_selection(user_id) != selection
                    or transaction.starter_character(user_id)[0] != character["char_id"]
                    or not transaction.starter_inventory_initialized(user_id)):
                raise InventoryConflict("starter selection conflicts with existing save")
            return True
        transaction.create_starter_save(
            user_id, selection, character["char_id"], commander_rules["initial_total_experience"])
        transaction.create_wallet(user_id, initial_wallet["initial_money"], initial_wallet["initial_anitama"])
        rules = commander_state.recovery_rules(commander_rules["initial_level"], resource_rules)
        recovery.initialize_in_transaction(transaction, user_id, rules,
                                           resource_rules["initial_stamina"], resource_rules["initial_bp"])
        transaction.create_home_settings(
            user_id, None, json.dumps(dict(home_rules["initial_settings"])), "[]", "[]")
        transaction.add_character(user_id, character["char_id"], character["serial_no"], data)
        transaction.initialize_starter_formation(user_id, character["char_id"], character["serial_no"])
        transaction.commit()
        return True


def initialize_starter_inventory(db, user_id, character):
    """由已有存档及模拟教程角色初始化，不覆盖现有库存或编队。"""
    data = _encode_character(character)
    with database.character_inventory_transaction(db, write=True, auto_commit=True) as transaction:
        row = transaction.starter_character(user_id)
        if row is None:
            return None
        if transaction.starter_inventory_initialized(user_id):
            return True
        if row[0] != character["char_id"]:
            raise ValueError("starter character does not match save")
        if transaction.has_inventory_or_formation(user_id):
            raise InventoryConflict("character inventory already initialized")
        transaction.add_character(user_id, character["char_id"], character["serial_no"], data)
        transaction.initialize_starter_formation(user_id, character["char_id"], character["serial_no"])
        return True


def stock(db, user_id):
    with database.character_inventory_transaction(db) as transaction:
        if not transaction.save_exists(user_id):
            return None
        rows = transaction.character_stock(user_id)
        return {"stock_array": [json.loads(row[0]) for row in rows]}


def mypage_stock(db, user_id):
    result = stock(db, user_id)
    return None if result is None else {"stockCharaList": result["stock_array"]}


def count(db, user_id):
    with database.character_inventory_transaction(db) as transaction:
        if not transaction.save_exists(user_id):
            return None
        return {"num": transaction.character_count(user_id)}


def _empty_slot():
    skill = {key: "" for key in character_detail.SKILL_STRINGS}
    skill.update({key: 0 for key in character_detail.SKILL_INTS})
    skill.update({key: 0.0 for key in character_detail.SKILL_NUMBERS})
    param = {key: 0 for key in (character_definitions.PARAM_IDENTIFIERS
                               | character_definitions.PARAM_INTS
                               | character_definitions.PARAM_LONGS)}
    param.update({key: 0.0 for key in character_definitions.PARAM_DOUBLES})
    param.update({key: "" for key in character_definitions.PARAM_STRINGS})
    special = {key: "" for key in character_detail.SPECIAL_STRINGS}
    special.update({key: 0 for key in character_detail.SPECIAL_INTS})
    param.update({"has_description": False, "em_spat": special,
                  **{key: dict(skill) for key in character_definitions.SKILLS}})
    return {
        "auto_sell_awake_ret": False,
        "char_id": -1, "serial_no": 0, "lv": 0, "exp": 0,
        "param": param,
        "awake_param": {"hp_up": 0, "atk_up": 0, "rec_up": 0, "sp_up": 0,
                        "lv": 0, "lv_max": False, "cost": 0, "sell": 0, "awake_model_id": 0},
        "entry_date": 0, "new_flag": False, "favorites": 0, "awake": 0,
        "grace": [], "skill": [], "grace_num": 0, "costume_change_id": 0,
        "is_first": False, "isGraceSynthesis": False, "uid": 0,
    }


def save_formation(db, user_id, equip_tbl_id, tables):
    """内部规范格式为 tblId 和 slotList；None 表示保留当前选择或空槽。"""
    if (equip_tbl_id is not None and not _integer(equip_tbl_id)) or not isinstance(tables, list):
        raise ValueError("invalid formation")
    seen_tables = set()
    for table in tables:
        if (not isinstance(table, dict) or set(table) != {"tblId", "slotList"}
                or not _integer(table["tblId"]) or table["tblId"] in seen_tables
                or not isinstance(table["slotList"], list)
                or len(table["slotList"]) > FORMATION_SLOTS):
            raise ValueError("invalid formation table")
        seen_tables.add(table["tblId"])
        seen_characters = set()
        for slot in table["slotList"]:
            if slot is None:
                continue
            if (not isinstance(slot, dict) or set(slot) != {"id", "sn"}
                    or not _integer(slot["id"]) or not _integer(slot["sn"])):
                raise ValueError("invalid formation slot")
            key = (slot["id"], slot["sn"])
            if key in seen_characters:
                raise ValueError("duplicate formation character")
            seen_characters.add(key)
    with database.character_inventory_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        if equip_tbl_id is None:
            current = transaction.selected_formation(user_id)
            if current is None:
                raise LookupError("formation not initialized")
            equip_tbl_id = current[0]
        for table in tables:
            for slot in table["slotList"]:
                if slot is not None and not transaction.owns_character(user_id, slot["id"], slot["sn"]):
                    raise LookupError("formation character not owned")
        for table in tables:
            table_id = table["tblId"]
            transaction.replace_formation(user_id, table_id, table["slotList"])
        if not transaction.formation_exists(user_id, equip_tbl_id):
            raise LookupError("selected formation not found")
        transaction.select_formation(user_id, equip_tbl_id)
        transaction.commit()
        return True


class FormationUnavailable(LookupError):
    def __init__(self, reason, message):
        self.reason = reason
        super().__init__(message)


def equip_data(db, user_id):
    with database.character_inventory_transaction(db, snapshot=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        selected = transaction.selected_formation(user_id)
        if selected is None:
            raise FormationUnavailable("formation_not_initialized", "formation not initialized")
        rows = transaction.formation_data(user_id)
        tables = []
        for table_id, position, char_id, data in rows:
            if not tables or tables[-1]["tbl_id"] != table_id:
                tables.append({"tbl_id": table_id, "charaList": []})
            if position is not None:
                if char_id is not None and data is None:
                    raise FormationUnavailable(
                        "formation_inventory_reference_missing", "formation character missing from inventory")
                character = _empty_slot() if data is None else json.loads(data)
                param = character.get("param")
                if (not isinstance(param, dict) or not isinstance(param.get("em_name"), str)
                        or not isinstance(character.get("awake_param"), dict)
                        or any(not isinstance(param.get(key), dict)
                               for key in ("em_spat", "em_cnat", "em_cnat2"))):
                    raise FormationUnavailable("formation_character_not_cloneable",
                                               "formation character is not cloneable")
                tables[-1]["charaList"].append(character)
        if not any(table["tbl_id"] == selected[0] for table in tables):
            raise FormationUnavailable("selected_formation_missing", "selected formation missing")
        for table in tables:
            if len(table["charaList"]) > FORMATION_SLOTS:
                raise FormationUnavailable("formation_slot_count_exceeded", "formation exceeds client slot count")
            table["charaList"].extend(
                _empty_slot() for _ in range(FORMATION_SLOTS - len(table["charaList"])))
        return {"equipData": {"equip_tbl_id": selected[0], "tbl_list": tables}}


def home_party(db, user_id):
    equipment = equip_data(db, user_id)
    if equipment is None:
        return None
    data = equipment["equipData"]
    selected = next((table for table in data["tbl_list"]
                     if table["tbl_id"] == data["equip_tbl_id"]), None)
    if selected is None:
        raise LookupError("formation not initialized")
    party = []
    occupied = False
    for character in selected["charaList"]:
        if character["char_id"] == -1:
            party.append({"iImageNo": -1, "iAttribute": 0})
            continue
        param = character.get("param")
        if (not isinstance(param, dict)
                or not _integer(param.get("model_id"))
                or not _integer(param.get("em_attribute"))):
            raise LookupError("character appearance unavailable")
        party.append({"iImageNo": param["model_id"], "iAttribute": param["em_attribute"]})
        occupied = True
    if not occupied:
        raise LookupError("formation has no characters")
    return party
