"""Management of owned instances and formations, never character definitions."""

from database import catalog_queries as queries, core
from database.character import CharacterInventoryTransaction
from database.core import revision
from game import character_inventory, character_synthesis, numeric_rules
from game.domain import character_instance
from game.domain.numeric_rules import is_client_int

from game.player import require_player, validate_user_id

PAGE_SIZE = 50


def _instance(row):
    data = row[0]
    character_inventory.encode_character(data)
    if data["char_id"] != row[1] or data["serial_no"] != row[2]:
        raise ValueError("stored instance identity mismatch")
    values = {key: data[key] for key in ("lv", "exp", "favorites", "new_flag") if key in data}
    for key in ("grace_num", "isGraceSynthesis"):
        if key in data:
            values[key] = data[key]
    if "lv" in data["awake_param"]:
        values["awake_lv"] = data["awake_param"]["lv"]
    for key in ("hp_up", "atk_up", "rec_up"):
        if key in data["awake_param"]:
            values[key] = data["awake_param"][key]
    maximum = row[4]
    return {"char_id": row[1], "serial_no": row[2], "name": row[3], "values": values,
            "uid": str(data["param"]["model_id"]),
            "max_level": maximum, "grace_max": row[5], "revision": revision(data)}


def instances(path, user_id, page=1):
    validate_user_id(user_id)
    if type(page) is not int or not 1 <= page <= 2 ** 31:
        raise ValueError("invalid instance page")
    with core.connect(path) as db:
        require_player(db, user_id)
        rows = db.execute(queries.instance_page(user_id, page, PAGE_SIZE)).fetchall()
        definitions = {row[0]: row[9:] for row in rows}
        decoded = CharacterInventoryTransaction.decode_instances(row[:9] for row in rows)
        return {
            "total": queries.instance_count(db, user_id),
            "page": page, "page_size": PAGE_SIZE,
            "instances": [_instance((data, key, serial, *definitions[key]))
                          for data, key, serial in decoded],
        }


def _edit_definitions(db, changes):
    # Lock target definitions in stable order before reading any growth rules.
    reader = db.reader(shared=True)
    keys = sorted({change["char_id"] for change in changes})
    definitions = {key: queries.instance_definition(reader, key) for key in keys}
    fields = {field for change in changes for field in change["changes"]}
    rules = numeric_rules.load_character_progression(reader) if fields & {"lv", "exp"} else None
    limit = character_synthesis.load_rules(reader)["awakening_max_level"] if "awake_lv" in fields else None
    return definitions, rules, limit


def update_instances(path, user_id, changes):
    validate_user_id(user_id)
    if not isinstance(changes, list) or not 1 <= len(changes) <= 100:
        raise ValueError("provide between 1 and 100 instance changes")
    seen, results = set(), []
    for change in changes:
        if (not isinstance(change, dict)
                or set(change) != {"char_id", "serial_no", "expected", "changes"}
                or not is_client_int(change["char_id"])
                or not is_client_int(change["serial_no"])
                or not isinstance(change["expected"], str)
                or not isinstance(change["changes"], dict) or not change["changes"]
                or not set(change["changes"]) <= {"lv", "exp", "favorites", "new_flag",
                                                 "awake_lv", "hp_up", "atk_up", "rec_up",
                                                 "grace_num", "isGraceSynthesis"}):
            raise ValueError("invalid instance change")
        key = (change["char_id"], change["serial_no"])
        if key in seen:
            raise ValueError("duplicate instance change")
        seen.add(key)
    with core.transaction(path, CharacterInventoryTransaction) as tx:
        db = tx.connection
        definitions, rules, limit = _edit_definitions(db, changes)
        require_player(db, user_id)
        for change in changes:
            key = (change["char_id"], change["serial_no"])
            data = tx.owned_character(user_id, *key)
            if data is None:
                raise LookupError("character instance not owned")
            definition = definitions[key[0]]
            current = _instance((data, *key, *definition))
            if current["revision"] != change["expected"]:
                raise ValueError("character instance changed since it was loaded")
            edits = change["changes"]
            character_instance.apply_edits(data, edits, current, rules, limit)
            encoded = character_inventory.encode_character(data)
            tx.update_character(user_id, *key, encoded)
            results.append(_instance((encoded, *key, *definition)))
    return {"instances": results}


def _formation(transaction, user_id):
    selected, formations = character_inventory.formation_tables(transaction, user_id)
    tables = []
    for table_id, members in formations.items():
        slots = [None if member is None else {"id": member[0], "sn": member[1]} for member in members]
        tables.append({"tblId": table_id, "slotList": slots})
    values = {"equip_tbl_id": selected, "tables": tables}
    return {"values": values, "revision": revision(values)}


def formation(path, user_id):
    validate_user_id(user_id)
    with core.transaction(path, CharacterInventoryTransaction, write=False) as transaction:
        db = transaction.connection
        require_player(db, user_id)
        result = _formation(transaction, user_id)
        result["choices"] = [{"id": key, "sn": serial, "name": name}
                             for key, serial, name in db.execute(queries.formation_choices(user_id))]
        return result


def update_formation(path, user_id, changes, expected):
    validate_user_id(user_id)
    if (not isinstance(changes, dict) or not changes
            or not set(changes) <= {"equip_tbl_id", "tables"} or not isinstance(expected, str)):
        raise ValueError("invalid formation changes")
    with core.transaction(path, CharacterInventoryTransaction) as transaction:
        require_player(transaction.connection, user_id)
        current = _formation(transaction, user_id)
        if current["revision"] != expected:
            raise ValueError("formation changed since it was loaded")
        tables = changes.get("tables", [])
        if not isinstance(tables, list) or len(tables) > 100:
            raise ValueError("invalid formation tables")
        if any(not isinstance(table, dict) or not isinstance(table.get("slotList"), list)
               or len(table["slotList"]) != character_inventory.FORMATION_SLOTS for table in tables):
            raise ValueError("each formation must have exactly five slots")
        existing = {table["tblId"] for table in current["values"]["tables"]}
        selected_id = changes.get("equip_tbl_id", current["values"]["equip_tbl_id"])
        if (type(selected_id) is not int or selected_id not in existing
                or any(type(table.get("tblId")) is not int or table["tblId"] not in existing for table in tables)):
            raise ValueError("only existing formations can be edited")
        character_inventory.save_formation_in_transaction(
            transaction, user_id, changes.get("equip_tbl_id"), tables)
        result = _formation(transaction, user_id)
        selected = next(table for table in result["values"]["tables"]
                        if table["tblId"] == result["values"]["equip_tbl_id"])
        if not any(slot is not None for slot in selected["slotList"]):
            raise ValueError("selected formation must contain an owned character")
        return result
