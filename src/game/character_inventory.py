"""自建角色库存和编队存储；授予数据、槽位规则和原服务规则尚未确认。"""

import copy
import json

from database import card_queries, character as store, core, definitions as definition_database, inventory
from database.character import CharacterInventoryTransaction
from game import (
    character_collection, character_definitions, commander_state,
    mobage_account, numeric_rules, puzzle_rules, recovery, restaurant, skill_definitions,
)
from game.domain.formation import FORMATION_SLOTS, LEADER_SLOT, starter_slots
from game.domain.numeric_rules import (
    MAX_CLIENT_INT, character_cumulative_experience_for_level, is_client_int, unit_table, validate_display_name,
)


# MyPageEquip.GetNumTable uses this as capacity even before all presets exist.
# 原版编队视频和武将攻略长图均显示「部隊 1/20」。
FORMATION_TABLES = 20


class InventoryConflict(LookupError):
    pass


class FavoriteError(InventoryConflict):
    """A character selected for consumption is now marked as a favorite."""


def check_grace_capacity(connection, character_id, maximum):
    for instance in inventory.owned_instances(connection, character_id):
        slots = instance.get("grace_num", 0)
        if type(slots) is not int or slots < 0:
            raise ValueError("invalid owned instance grace count")
        if slots > maximum:
            raise ValueError("grace capability is below an owned instance")


def _settings(connection, user_id, character_id, serial_no):
    row = card_queries.settings(connection, user_id, character_id, serial_no, LEADER_SLOT)
    return row if row and row[1] and row[2] else None


def read_character_settings(path, user_id, character_id, serial_no):
    with core.read(path) as connection:
        row = _settings(connection, user_id, character_id, serial_no)
    if row is None:
        return None
    leader = row[8:10] == (character_id, serial_no)
    return dict(auto_sell=bool(row[4]), auto_awake=bool(row[5]), is_high_resolution=bool(row[6]),
                is_own=bool(row[3]), is_restaurant=leader, manpuku_rate=float(row[7]) if leader else 0.0)


def validate_character_settings(auto_sell, auto_awake):
    if auto_sell and auto_awake:
        raise ValueError("conflicting character settings")


def update_character_settings(path, user_id, character_id, auto_sell, auto_awake):
    with core.transaction(path) as connection:
        if _settings(connection, user_id, character_id, 0) is None:
            return False
        card_queries.save_settings(connection, user_id, character_id, auto_sell, auto_awake)
        return True


def starter_inventory_initialized(db, user_id):
    with core.transaction(db, CharacterInventoryTransaction, write=False) as transaction:
        return transaction.starter_inventory_initialized(user_id)


def _json_type(value):
    return {dict: "object", list: "array", str: "string", int: "integer",
            float: "number", bool: "boolean", type(None): "null"}.get(type(value), "non_json")


def _clone_issues(character):
    """Only the object/string requirements already enforced for StockChara.Clone."""
    issues = []

    def require(parent, key, expected, path):
        if key not in parent or not isinstance(parent[key], expected):
            issues.append({"field": path, "expected": "object" if expected is dict else "string",
                           "actual": _json_type(parent[key]) if key in parent else "missing"})
            return False
        return True

    if not isinstance(character, dict):
        return [{"field": "$", "expected": "object", "actual": _json_type(character)}]
    if require(character, "param", dict, "param"):
        require(character["param"], "em_name", str, "param.em_name")
        for key in ("em_spat", "em_cnat", "em_cnat2"):
            require(character["param"], key, dict, "param." + key)
    require(character, "awake_param", dict, "awake_param")
    return issues


def encode_character(character):
    issues = _clone_issues(character)
    if issues:
        raise ValueError("invalid character instance: " + json.dumps(issues, ensure_ascii=True))
    if (not isinstance(character, dict) or not is_client_int(character.get("char_id"))
            or not is_client_int(character.get("serial_no"))
            or not is_client_int(character.get("lv")) or character["lv"] == 0
            or not is_client_int(character.get("exp"))
            or not isinstance(character.get("param"), dict)
            or character["param"].get("em_id") != character["char_id"]
            or type(character["param"].get("em_id")) is not int):
        raise ValueError("invalid character instance")
    try:
        data = json.dumps(character, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        data = json.loads(data)
        # Android LitJson 无法将 Int64 转为 UInt64。库存和抽取凭据统一保存资源模型号。
        if "uid" in data or "costume_change_id" in data:
            model = data["param"]["model_id"]
            if not is_client_int(model):
                raise ValueError("invalid character resource ID")
            data["uid"] = model
        # Gameplay levels are projected onto the response from the current catalog.
        for field in puzzle_rules.AWAKE_THRESHOLDS:
            data["param"].pop(field, None)
    except (ValueError, TypeError, RecursionError):
        raise ValueError("invalid character instance") from None
    return data


def stock_instance(tx, user, char, serial, *, stored=False):
    if tx.in_storage(user, char, serial) != stored:
        return None
    return tx.owned_character(user, char, serial)


def can_equip(tx, user, char, serial):
    return not tx.in_storage(user, char, serial) and tx.owns_character(user, char, serial)


def inventory_capacity(tx, user, char):
    total, owned, previous = tx.inventory_serials(user, char)
    return total, max((n for n in (owned, previous) if n is not None), default=None)


def check_grant_star(tx, key, expected):
    # 发放请求持有的目录可能早于后台最近一次发布。
    actual = store.locked_star(tx, key)
    if actual is None:
        raise LookupError("character definition missing")
    if actual != expected:
        raise LookupError("character rarity changed during grant")


def add_character(tx, user, char, serial, data):
    core.require_save(tx, user)
    check_grant_star(tx, char, data["param"]["rarity_id"])
    tx.add_character(user, char, serial, data)
    # INetReqDukan 的发现记录在消耗实例后仍然有效。
    tx.record_serial(user, char, serial)


class GrantBatch:
    """One player, one transaction, consecutive grants without intervening removals."""

    def __init__(self, transaction, user, catalog):
        self.tx = transaction
        self.user = user
        self.catalog = catalog
        self.initial = None
        self.progression = None
        self.last = {}
        self.grace = {}
        self.total = 0

    def grant(self, char, *, level=None):
        row = (self.catalog or {}).get(char)
        if not row or row.get("resource_only") or row.get("model_id", 0) <= 0:
            raise LookupError("unavailable character")
        if char not in self.last:
            self.total, self.last[char] = inventory_capacity(self.tx, self.user, char)
            self.grace[char] = self.tx.grace_capability(char, shared=True)
        previous = self.last[char]
        serial = 0 if previous is None else previous + 1
        if self.total >= MAX_CLIENT_INT or serial > MAX_CLIENT_INT:
            raise OverflowError("character inventory capacity exceeded")
        if self.initial is None:
            self.initial = character_definitions.values(definition_database.shared(self.tx))
        unit = character_definitions.new_instance(self.catalog, char, serial, self.initial)
        if level is not None:
            if self.progression is None:
                self.progression = numeric_rules.load_character_progression(definition_database.shared(self.tx))
            unit["exp"] = character_cumulative_experience_for_level(
                level, self.progression, unit["param"]["em_maxlv"], table=unit_table(unit["param"]))
            unit["lv"] = level
        unit["is_first"] = previous is None
        add_character(self.tx, self.user, char, serial, encode_character(unit))
        self.total += 1
        self.last[char] = serial
        return project_grace_capability(unit, self.grace[char])


def begin_starter_save(tx, user, selection, character):
    mobage_account.ensure_account(tx, user)
    if not tx.create_save(user, character):
        return False
    tx.start_tutorial(user)
    tx.add_selection(user, selection)
    return True


def initialize_starter_formation(tx, user, char, serial):
    if not can_equip(tx, user, char, serial):
        raise core.StorageConflict("character not owned")
    table, _ = LEADER_SLOT
    tx.insert_formation(user, table, starter_slots(char, serial))
    tx.select_formation(user, table)
    tx.mark_inventory_initialized(user)


def acquire_starter(db, user_id, selection, character_id, catalog):
    """Create the save and acquire only its selected starter in one transaction."""
    if type(selection) is not int or selection not in (0, 1, 2):
        raise ValueError("invalid tutorial selection")
    with core.transaction(db, CharacterInventoryTransaction) as transaction:
        state = transaction.starter_state(user_id)
        if state is None and not begin_starter_save(transaction, user_id, selection, character_id):
            state = transaction.starter_state(user_id, current=True)
            if state is None:
                raise InventoryConflict("starter save was not created")
        if state is not None:
            if state != (character_id, selection, 1):
                raise InventoryConflict("starter selection conflicts with existing save")
            return True
        _initialize_player(transaction, user_id, character_id, catalog, transaction.account_display_name(user_id))
        return True


def _initialize_player(transaction, user_id, character_id, catalog, display_name):
    definitions = definition_database.shared(transaction)
    character = character_definitions.stock_character(catalog, character_id, db=definitions)
    commander_rules = numeric_rules.load_commander_progression(definitions)
    initial_wallet = numeric_rules.load_economy_rewards(definitions)
    resource_rules = numeric_rules.load_recovery_rules(definitions)
    home_rules = numeric_rules.load_home_menu(definitions)
    data = encode_character(character)
    transaction.initialize_commander_experience(user_id, commander_rules["initial_total_experience"])
    transaction.create_wallet(user_id, initial_wallet["initial_money"], initial_wallet["initial_anitama"])
    rules = commander_state.recovery_rules(commander_rules["initial_level"], resource_rules)
    recovery.initialize_in_transaction(transaction, user_id, rules,
                                       resource_rules["initial_stamina"], resource_rules["initial_bp"])
    if display_name is None:
        display_name = home_rules["initial_display_name"]
    else:
        validate_display_name(display_name)
    transaction.create_home_settings(
        user_id, display_name, dict(home_rules["initial_settings"]))
    add_character(transaction, user_id, character["char_id"], character["serial_no"], data)
    initialize_starter_formation(transaction, user_id, character["char_id"], character["serial_no"])


def stock(db, user_id, catalog=None, *, path="stock", stored=False):
    with core.transaction(db, CharacterInventoryTransaction, write=False) as transaction:
        if not transaction.save_exists(user_id):
            return None
        rows = transaction.character_stock(user_id, stored=stored)
        capabilities = None
        characters = []
        for character, char_id, serial_no in rows:
            location = f"{path}[{len(characters)}]"
            projected = _project_character(character, char_id, serial_no, catalog, None,
                                           None, None, location)
            if "em_grace_max" in projected["param"]:
                if capabilities is None:
                    capabilities = transaction.grace_capabilities(user_id)
                projected = project_grace_capability(projected, capabilities.get(char_id))
            characters.append(projected)
        return characters


def stock_display_models(db, user_id, catalog):
    with core.transaction(db, CharacterInventoryTransaction, write=False) as tx:
        rows = tx.character_stock(user_id)
    models = set()
    for unit, char_id, _ in rows:
        character_definitions.project_awake_model(unit["awake_param"], catalog[char_id])
        models.add(display_model(unit))
    return models


def count(db, user_id):
    with core.transaction(db, CharacterInventoryTransaction, write=False) as transaction:
        if not transaction.save_exists(user_id):
            return None
        return transaction.character_count(user_id)


def _empty_slot():
    skill = {key: "" for key in skill_definitions.SKILL_STRINGS}
    skill.update({key: 0 for key in skill_definitions.SKILL_INTS})
    skill.update({key: 0.0 for key in skill_definitions.SKILL_NUMBERS})
    param = {key: 0 for key in (character_definitions.PARAM_IDENTIFIERS
                               | character_definitions.PARAM_INTS
                               | character_definitions.PARAM_LONGS)}
    param.update({key: 0.0 for key in character_definitions.PARAM_DOUBLES})
    param.update({key: "" for key in character_definitions.PARAM_STRINGS})
    special = {key: "" for key in skill_definitions.SPECIAL_STRINGS}
    special.update({key: 0 for key in skill_definitions.SPECIAL_INTS})
    param.update({"has_description": False, "em_spat": special,
                  **{key: dict(skill) for key in skill_definitions.SKILLS}})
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


def project_grace_capability(character, maximum):
    projected = copy.deepcopy(character)
    if maximum is not None and (type(maximum) is not int or not 0 <= maximum <= 2):
        raise ValueError("invalid grace capability")
    current = projected.get("grace_num", 0)
    if type(current) is not int or not 0 <= current <= 2 or (maximum is not None and current > maximum):
        raise ValueError("character grace slots exceed configured capability")
    # KagoHouju preselects the last grace_num entries, including empty slots.
    for _ in range(current - len(projected.get("grace", []))):
        projected.setdefault("grace", []).append(dict(
            em_grace_id=-1, em_icon_id=0, em_effect_id=0, em_rarity=0, em_name="", em_explain=""))
    projected["param"]["em_grace_max"] = current if maximum is None else maximum
    if maximum:
        projected["isGraceSynthesis"] = True
    return projected


def save_player_formation(db, user_id, equip_tbl_id, tables, catalog):
    """Check the same costs and presets the client sees before committing any edits."""
    changed = {table["tblId"] for table in tables}
    if equip_tbl_id is not None:
        changed.add(equip_tbl_id)
    if not changed or max(changed) >= FORMATION_TABLES:
        raise ValueError("missing or invalid formation number")
    with core.transaction(db, CharacterInventoryTransaction) as tx:
        if not save_formation_in_transaction(tx, user_id, equip_tbl_id, tables):
            return None
        validate_formation_costs(tx, user_id, catalog, changed)
        return True


def validate_formation_costs(tx, user_id, catalog, changed):
    equip = equip_data_in_transaction(tx, user_id, catalog)["equipData"]
    rules = numeric_rules.load_commander_progression(tx)
    level = commander_state.position(tx, user_id, rules).level
    limit = commander_state.limits(level, rules)["pl_maxcost"]
    for table in equip["tbl_list"]:
        active = table["tbl_id"] == equip["equip_tbl_id"]
        if not active and table["tbl_id"] not in changed:
            continue
        units = [unit for unit in table["charaList"] if unit["char_id"] != -1]
        # MyPageCharaFormation 0x554EEC skips removal for the leader slot.
        if (active or units) and table["charaList"][0]["char_id"] == -1:
            raise LookupError("formation requires a leader")
        check_team_cost(units, limit)


def check_team_cost(slots, limit):
    if sum(unit["param"]["cost"] for unit in slots if unit["char_id"] != -1) > limit:
        raise LookupError("formation exceeds commander cost limit")


def replace_formation_member(inv, user, catalog, source, target):
    tables = {}
    changed = set()
    for table, pos, char, serial, _ in inv.formation_data(user):
        if pos is None:
            continue
        slots = tables.setdefault(table, [None] * FORMATION_SLOTS)
        if (char, serial) == source:
            char, serial = target
            changed.add(table)
        if char is not None:
            slots[pos] = dict(id=char, sn=serial)
    for table in changed:
        replace_formation(inv, user, table, tables[table])
    validate_formation_costs(inv, user, catalog, changed)


def replace_formation(tx, user, table, slots):
    if any(slot is not None and not can_equip(tx, user, slot["id"], slot["sn"]) for slot in slots):
        raise LookupError("formation character not owned")
    restaurant.leader_change(tx, user, table, slots)
    tx.replace_formation(user, table, slots)


# MyPageEquip.ChangeTable (0x5CCF5C) 复制首格，MyPageCharaFormation (0x554EEC) 跳过清空首格。
# 后排可以为空。编队费用取 CharacterParamResponse.cost (0x753F68)，与觉醒费用无关。
def save_formation_in_transaction(transaction, user_id, equip_tbl_id, tables):
    """内部规范格式为 tblId 和 slotList；None 表示保留当前选择或空槽。"""
    if (equip_tbl_id is not None and not is_client_int(equip_tbl_id)) or not isinstance(tables, list):
        raise ValueError("invalid formation")
    seen_tables = set()
    for table in tables:
        if (not isinstance(table, dict) or set(table) != {"tblId", "slotList"}
                or not is_client_int(table["tblId"]) or table["tblId"] in seen_tables
                or not isinstance(table["slotList"], list)
                or len(table["slotList"]) > FORMATION_SLOTS):
            raise ValueError("invalid formation table")
        seen_tables.add(table["tblId"])
        seen_characters = set()
        for slot in table["slotList"]:
            if slot is None:
                continue
            if (not isinstance(slot, dict) or set(slot) != {"id", "sn"}
                    or not is_client_int(slot["id"]) or not is_client_int(slot["sn"])):
                raise ValueError("invalid formation slot")
            key = (slot["id"], slot["sn"])
            if key in seen_characters:
                raise ValueError("duplicate formation character")
            seen_characters.add(key)
    if not transaction.save_exists(user_id):
        return None
    if equip_tbl_id is None:
        current = transaction.selected_formation(user_id)
        if current is None:
            raise LookupError("formation not initialized")
        equip_tbl_id = current[0]
    for table in tables:
        replace_formation(transaction, user_id, table["tblId"], table["slotList"])
    if not transaction.formation_exists(user_id, equip_tbl_id):
        raise LookupError("selected formation not found")
    transaction.select_formation(user_id, equip_tbl_id)
    return True


class FormationUnavailable(LookupError):
    def __init__(self, reason, message, *, diagnostics=None):
        self.reason = reason
        self.diagnostics = diagnostics
        super().__init__(message)


def _formation_diagnostics(selected, table_id, position, char_id, serial_no, source,
                           response_path, character, issues):
    def identifier(value):
        return value if type(value) is int or value is None else {"actual_type": _json_type(value)}

    result = {
        "function": ("character_inventory.equip_data" if selected is not None
                     else "character_inventory.stock" if response_path.startswith("stock")
                     else "gacha.draw"),
        "validator": "character_inventory._clone_issues",
        "selected_table_id": identifier(selected), "table_id": identifier(table_id),
        "slot_position": identifier(position), "char_id": identifier(char_id),
        "serial_no": identifier(serial_no), "source": source, "response_path": response_path,
        "issues": [{**issue, "source_path": source + (
            "" if issue["field"] == "$" else "." + issue["field"]),
                    "response_path": response_path + (
                        "" if issue["field"] == "$" else "." + issue["field"])} for issue in issues],
    }
    if isinstance(character, dict):
        result["instance_identity"] = {
            key: identifier(character[key]) for key in ("char_id", "serial_no") if key in character}
        param = character.get("param")
        if isinstance(param, dict):
            result["definition_identity"] = {
                key: identifier(param[key]) for key in ("em_id", "model_id", "book_no", "rarity_id")
                if key in param}
    return result


def _project_character(character, char_id, serial_no, catalog, selected, table_id, position, response_path):
    issues = _clone_issues(character)
    if not issues and catalog is None:
        return character
    param = character.get("param") if isinstance(character, dict) else None
    if isinstance(param, dict):
        for key in ("em_cnat3", "em_cnat4"):
            if key in param and not isinstance(param[key], dict):
                issues.append({"field": "param." + key, "expected": "object", "actual": _json_type(param[key])})
    failure = "invalid_character_instance"
    if not issues and isinstance(catalog, dict) and char_id in catalog:
        failure = "character_identity_or_definition_mismatch"
        definition = catalog[char_id]
        param = character["param"]
        if (isinstance(definition, dict) and isinstance(definition.get("param"), dict)
                and type(char_id) is int and type(serial_no) is int
                and type(character.get("char_id")) is int and character["char_id"] == char_id
                and type(character.get("serial_no")) is int and character["serial_no"] == serial_no
                and type(param.get("em_id")) is int and param["em_id"] == char_id
                and type(param.get("model_id")) is int
                and type(definition.get("id")) is int and definition["id"] == char_id
                and type(definition.get("model_id")) is int
                and param["model_id"] == definition["model_id"]
                and type(param.get("book_no")) is int
                and type(param.get("rarity_id")) is int
                and param["rarity_id"] == definition["param"].get("rarity_id")):
            source = character_definitions._parameters(definition["param"])
            if source["em_id"] == char_id and source["model_id"] == param["model_id"]:
                projected = copy.deepcopy(character)
                projected["uid"] = source["model_id"]
                projected["param"]["has_description"] = character_collection.has_description(definition)
                # UICommonCharaList mode 12 (0x743E40–0x743E94) grays
                # unawakened "first" forms. Project the selectable form
                # here, leaving acquisition receipts and first_flag intact.
                if definition.get("costume_model_id"):
                    projected["is_first"] = False
                projected["awake_param"]["cost"] = definition["awake_param"]["cost"]
                character_definitions.project_awake_model(projected["awake_param"], definition)
                character_definitions.project_stats(projected, source)
                return projected
    elif not issues:
        failure = "complete_character_definition_unavailable"
    diagnostics = _formation_diagnostics(selected, table_id, position, char_id, serial_no,
                                         "character_instance", response_path, character, issues)
    diagnostics["projection_failure"] = failure
    raise FormationUnavailable(
        "formation_character_not_cloneable", "character is not cloneable",
        diagnostics=diagnostics)


def equip_data(db, user_id, catalog=None):
    with core.transaction(db, CharacterInventoryTransaction, write=False) as transaction:
        return equip_data_in_transaction(transaction, user_id, catalog)


def equip_data_in_transaction(transaction, user_id, catalog):
    if not transaction.save_exists(user_id):
        return None
    selected, formations = formation_tables(transaction, user_id)
    capabilities = None
    tables = []
    for index, (table_id, members) in enumerate(formations.items()):
        slots = []
        for position, member in enumerate(members):
            char_id, serial_no, data = member or (None, None, None)
            response_path = f"equipData.tbl_list[{index}].charaList[{position}]"
            character = _empty_slot() if data is None else _project_character(
                data, char_id, serial_no, catalog, selected, table_id, position, response_path)
            if data is not None and "em_grace_max" in character["param"]:
                if capabilities is None:
                    capabilities = transaction.grace_capabilities(user_id)
                character = project_grace_capability(character, capabilities.get(char_id))
            issues = _clone_issues(character)
            if issues:
                raise FormationUnavailable(
                    "formation_character_not_cloneable", "formation character is not cloneable",
                    diagnostics=_formation_diagnostics(
                        selected, table_id, position, char_id, serial_no,
                        "character_inventory._empty_slot" if data is None else "character_instance",
                        response_path,
                        character, issues))
            slots.append(character)
        tables.append({"tbl_id": table_id, "charaList": slots})
    return {"equipData": {"equip_tbl_id": selected, "tbl_list": tables}}


def formation_tables(transaction, user_id):
    selected = transaction.selected_formation(user_id)
    if selected is None:
        raise FormationUnavailable("formation_not_initialized", "formation not initialized")
    # INetReqEquipData keeps each table and its five positions, including empty slots.
    rows = transaction.formation_data(user_id)
    tables = {}
    for table_id, position, char_id, serial_no, data in rows:
        slots = tables.setdefault(table_id, [])
        if position is None:
            continue
        if type(position) is not int or not len(slots) <= position < FORMATION_SLOTS:
            raise FormationUnavailable("formation_slot_invalid", "invalid formation slot position")
        slots.extend([None] * (position - len(slots)))
        if char_id is not None and data is None:
            raise FormationUnavailable(
                "formation_inventory_reference_missing", "formation character missing from inventory",
                diagnostics=_formation_diagnostics(
                    selected[0], table_id, position, char_id, serial_no, "character_instance",
                    f"equipData.tbl_list[{len(tables) - 1}].charaList[{position}]",
                    None, [{"field": "$", "expected": "inventory row", "actual": "missing"}]))
        slots.append((char_id, serial_no, data) if data is not None else None)
    if selected[0] not in tables:
        raise FormationUnavailable("selected_formation_missing", "selected formation missing")
    for slots in tables.values():
        slots.extend([None] * (FORMATION_SLOTS - len(slots)))
    return selected[0], tables


def display_model(character):
    # StockChara.getModelId (0x6D750C). Resource numbers are one-based here.
    costume = character.get("costume_change_id", 0)
    awake = character["awake_param"].get("awake_model_id", 0)
    return costume if costume > 0 else awake if awake > 1 else character["param"]["model_id"]


def home_party_from_equipment(equipment):
    # v63000 INetHomeParam.ResponsePartyParam reads iImageNo and iAttribute per slot.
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
                or not is_client_int(param.get("model_id"))
                or not is_client_int(param.get("em_attribute"))):
            raise LookupError("character appearance unavailable")
        party.append({"iImageNo": display_model(character), "iAttribute": param["em_attribute"]})
        occupied = True
    if not occupied:
        raise LookupError("formation has no characters")
    return party
