"""Management of owned instances and formations, never character definitions."""

from sqlalchemy import func, select

from database import character, core
from database.card_queries import card_columns, same_card, stored
from database.core import revision
from database.inventory import _read_character, _update_character
from database.tables import (
    CharacterGraceCapabilities as Grace, CharacterInstanceNodes as Node, CharacterInstances as Card,
    CharacterParameters as Parameters, Characters,
)
from game import character_inventory, character_synthesis, numeric_rules
from game.domain import character_instance

from .definitions import PAGE_SIZE
from .records import require_player, validate_user_id


_DEFINITION = (Characters.name, Parameters.em_maxlv, Grace.max_slots)


def _page(user, page):
    # 分页以库存实例为单位，关联节点后再分页会截断实例。
    cards = (select(Card).where(Card.user_id == user).order_by(Card.char_id, Card.serial_no)
             .limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE).subquery())
    card = cards.c
    return (select(*card_columns(card), *_DEFINITION).select_from(cards)
            .outerjoin(Node, same_card(card, Node)).outerjoin(Characters, Characters.id == card.char_id)
            .outerjoin(Parameters, Parameters.id == Characters.id).outerjoin(Grace, Grace.char_id == Characters.id)
            .order_by(card.char_id, card.serial_no, Node.node))


def _definition(db, char_id):
    query = (select(*_DEFINITION).select_from(Characters)
             .outerjoin(Parameters, Parameters.id == Characters.id)
             .outerjoin(Grace, Grace.char_id == Characters.id).where(Characters.id == char_id))
    return db.execute(query).fetchone() or (None, None, None)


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
        rows = db.execute(_page(user_id, page)).fetchall()
        definitions = {row[0]: row[9:] for row in rows}
        decoded = character.CharacterInventoryTransaction.decode_instances(row[:9] for row in rows)
        return {
            "total": db.execute(select(func.count()).select_from(Card).where(Card.user_id == user_id)).fetchone()[0],
            "page": page, "page_size": PAGE_SIZE,
            "instances": [_instance((data, key, serial, *definitions[key]))
                          for data, key, serial in decoded],
        }


def _edit_definitions(db, changes):
    # Lock target definitions in stable order before reading any growth rules.
    reader = db.reader(shared=True)
    keys = sorted({change["char_id"] for change in changes})
    definitions = {key: _definition(reader, key) for key in keys}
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
                or not character_inventory.is_inventory_number(change["char_id"])
                or not character_inventory.is_inventory_number(change["serial_no"])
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
    with core.connect(path) as db, db:
        db.begin(write=True)
        definitions, rules, limit = _edit_definitions(db, changes)
        require_player(db, user_id)
        for change in changes:
            key = (change["char_id"], change["serial_no"])
            row = db.fetch(Card, Card.lv, Card.char_id, Card.serial_no,
                           user_id=user_id, char_id=key[0], serial_no=key[1]).fetchone()
            if row is None:
                raise LookupError("character instance not owned")
            row = (_read_character(db, user_id, *key), *row[1:], *definitions[key[0]])
            current = _instance(row)
            if current["revision"] != change["expected"]:
                raise ValueError("character instance changed since it was loaded")
            edits = change["changes"]
            data = row[0]
            character_instance.apply_edits(data, edits, current, rules, limit)
            encoded = character_inventory.encode_character(data)
            _update_character(db, user_id, *key, encoded)
            results.append(_instance((encoded, *key, row[3], row[4], row[5])))
    return {"instances": results}


def _formation(db, user_id):
    require_player(db, user_id)
    transaction = character.CharacterInventoryTransaction(db)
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
    validate_user_id(user_id)
    with core.connect(path) as db:
        result = _formation(db, user_id)
        result["choices"] = [{"id": key, "sn": serial, "name": name}
                             for key, serial, name in db.execute(select(Card.char_id, Card.serial_no, Characters.name)
                                 .outerjoin(Characters, Characters.id == Card.char_id)
                                 .where(Card.user_id == user_id, ~stored(Card)).order_by(Card.char_id, Card.serial_no))]
        return result


def update_formation(path, user_id, changes, expected):
    validate_user_id(user_id)
    if (not isinstance(changes, dict) or not changes
            or not set(changes) <= {"equip_tbl_id", "tables"} or not isinstance(expected, str)):
        raise ValueError("invalid formation changes")
    with core.connect(path) as db:
        db.begin(write=True)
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
            transaction = character.CharacterInventoryTransaction(db)
            existing = {table["tblId"] for table in current["values"]["tables"]}
            selected_id = changes.get("equip_tbl_id", current["values"]["equip_tbl_id"])
            if (type(selected_id) is not int or selected_id not in existing
                    or any(type(table.get("tblId")) is not int or table["tblId"] not in existing for table in tables)):
                raise ValueError("only existing formations can be edited")
            character_inventory.save_formation_in_transaction(
                transaction, user_id, changes.get("equip_tbl_id"), tables)
            result = _formation(db, user_id)
            selected = next(table for table in result["values"]["tables"]
                            if table["tblId"] == result["values"]["equip_tbl_id"])
            if not any(slot is not None for slot in selected["slotList"]):
                raise ValueError("selected formation must contain an owned character")
            return result
