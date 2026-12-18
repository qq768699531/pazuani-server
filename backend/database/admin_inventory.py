"""Management of owned instances and formations, never character definitions."""

import character_inventory
import character_synthesis
import database
import database.character
import database.core
import numeric_rules

from .admin_definitions import PAGE_SIZE, _STATEMENTS, _user_id
from .admin_player import revision
from .inventory import _read_character, _update_character, character_uid


def _require_player(db, user_id):
    if db.execute(_STATEMENTS["player"], (user_id,)).fetchone() is None:
        raise LookupError("player not found")


def _instance(row):
    data = row[0]
    character_inventory._encode_character(data)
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
            "uid": str(data.get("uid", character_uid(row[1], row[2]))),
            "max_level": maximum, "grace_max": row[5], "revision": revision(data)}


def instances(path, user_id, page=1):
    _user_id(user_id)
    if type(page) is not int or not 1 <= page <= 2 ** 31:
        raise ValueError("invalid instance page")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_read"])
        _require_player(db, user_id)
        return {
            "total": db.execute(_STATEMENTS["count_instances"], (user_id,)).fetchone()[0],
            "page": page, "page_size": PAGE_SIZE,
            "instances": [_instance((_read_character(db, user_id, row[1], row[2]), *row[1:]))
                          for row in db.execute(
                              _STATEMENTS["list_instances"], (user_id, PAGE_SIZE, (page - 1) * PAGE_SIZE))],
        }


def update_instances(path, user_id, changes):
    _user_id(user_id)
    if not isinstance(changes, list) or not 1 <= len(changes) <= 100:
        raise ValueError("provide between 1 and 100 instance changes")
    seen, results = set(), []
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            rules = numeric_rules.load_character_progression(db)
            _require_player(db, user_id)
            for change in changes:
                if (not isinstance(change, dict)
                        or set(change) != {"char_id", "serial_no", "expected", "changes"}
                        or not character_inventory._integer(change["char_id"])
                        or not character_inventory._integer(change["serial_no"])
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
                row = db.execute(_STATEMENTS["instance"], (user_id, *key)).fetchone()
                if row is None:
                    raise LookupError("character instance not owned")
                row = (_read_character(db, user_id, *key), *row[1:])
                current = _instance(row)
                if current["revision"] != change["expected"]:
                    raise ValueError("character instance changed since it was loaded")
                edits = change["changes"]
                data = row[0]
                if not set(edits) <= set(current["values"]):
                    raise ValueError("instance field is not initialized")
                if "lv" in edits or "exp" in edits:
                    maximum = current["max_level"]
                    if maximum is None:
                        raise LookupError("character level definition unavailable")
                    if "lv" in edits:
                        numeric_rules.validate_character_level(edits["lv"], rules, maximum)
                    if "exp" in edits:
                        level = numeric_rules.character_level_for_total_experience(edits["exp"], rules, maximum)
                        if "lv" in edits and edits["lv"] != level:
                            raise ValueError("character level and total experience disagree")
                        data["exp"], data["lv"] = edits["exp"], level
                    else:
                        data["lv"] = edits["lv"]
                        data["exp"] = numeric_rules.character_cumulative_experience_for_level(
                            data["lv"], rules, maximum)
                if "favorites" in edits:
                    if type(edits["favorites"]) is not int or edits["favorites"] not in (0, 1):
                        raise ValueError("invalid instance favorites")
                    data["favorites"] = edits["favorites"]
                if "new_flag" in edits:
                    if type(edits["new_flag"]) is not bool:
                        raise ValueError("invalid instance new flag")
                    data["new_flag"] = edits["new_flag"]
                if "isGraceSynthesis" in edits:
                    if type(edits["isGraceSynthesis"]) is not bool:
                        raise ValueError("invalid grace material flag")
                    data["isGraceSynthesis"] = edits["isGraceSynthesis"]
                if "grace_num" in edits:
                    maximum = current["grace_max"]
                    value = edits["grace_num"]
                    if type(value) is not int or maximum is None or not 0 <= value <= maximum:
                        raise ValueError("invalid grace slot count")
                    if value < len(data.get("grace", [])):
                        raise ValueError("grace slots below equipped effects")
                    data["grace_num"] = value
                if "awake_lv" in edits:
                    value = edits["awake_lv"]
                    maximum = character_synthesis.load_rules(db)["awakening_max_level"]
                    if type(value) is not int or not 0 <= value <= maximum:
                        raise ValueError("invalid awakening level")
                    data["awake_param"]["lv"] = value
                    data["awake_param"]["lv_max"] = value == maximum
                for field in ("hp_up", "atk_up", "rec_up"):
                    if field in edits:
                        if type(edits[field]) is not int or not 0 <= edits[field] <= character_inventory.MAX_INT:
                            raise ValueError("invalid awakening attribute")
                        data["awake_param"][field] = edits[field]
                encoded = character_inventory._encode_character(data)
                _update_character(db, user_id, *key, encoded)
                results.append(_instance((encoded, *key, row[3], row[4], row[5])))
    return {"instances": results}


def _formation(db, user_id):
    _require_player(db, user_id)
    transaction = database.character.CharacterInventoryTransaction(db)
    selected = transaction.selected_formation(user_id)
    if selected is None:
        raise LookupError("formation not initialized")
    tables = {}
    for table_id, position, char_id, serial_no, data in transaction.formation_data(user_id):
        table = tables.setdefault(table_id, {"tblId": table_id, "slotList": [None] * 5})
        if position is None:
            continue
        if type(position) is not int or not 0 <= position < 5:
            raise ValueError("invalid stored formation position")
        if char_id is not None:
            if data is None:
                raise LookupError("formation references an unowned character")
            table["slotList"][position] = {"id": char_id, "sn": serial_no}
    if selected[0] not in tables:
        raise LookupError("selected formation not found")
    values = {"equip_tbl_id": selected[0], "tables": list(tables.values())}
    return {"values": values, "revision": revision(values)}


def formation(path, user_id):
    _user_id(user_id)
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_read"])
        result = _formation(db, user_id)
        result["choices"] = [{"id": row[0], "sn": row[1], "name": row[2]}
                             for row in db.execute(_STATEMENTS["owned_choices"], (user_id,))]
        return result


def update_formation(path, user_id, changes, expected):
    _user_id(user_id)
    if (not isinstance(changes, dict) or not changes
            or not set(changes) <= {"equip_tbl_id", "tables"} or not isinstance(expected, str)):
        raise ValueError("invalid formation changes")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            current = _formation(db, user_id)
            if current["revision"] != expected:
                raise ValueError("formation changed since it was loaded")
            tables = changes.get("tables", [])
            if not isinstance(tables, list) or len(tables) > 100:
                raise ValueError("invalid formation tables")
            if any(not isinstance(table, dict) or not isinstance(table.get("slotList"), list)
                   or len(table["slotList"]) != 5 for table in tables):
                raise ValueError("each formation must have exactly five slots")
            transaction = database.character.CharacterInventoryTransaction(db)
            character_inventory.save_formation_in_transaction(
                transaction, user_id, changes.get("equip_tbl_id"), tables)
            result = _formation(db, user_id)
            selected = next(table for table in result["values"]["tables"]
                            if table["tblId"] == result["values"]["equip_tbl_id"])
            if not any(slot is not None for slot in selected["slotList"]):
                raise ValueError("selected formation must contain an owned character")
            return result
