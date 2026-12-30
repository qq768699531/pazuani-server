"""为库存和助战测试准备已有存档。"""

from sqlalchemy import select

import database.character
from database import tables
from game.character_collection import from_ids
from game.character_inventory import (
    InventoryConflict, _initialize_player, encode_character, equip_data, home_party_from_equipment,
    save_formation_in_transaction,
)


def initialize_helpers(db, catalog):
    """五系助战各有独立存档，不占用真实玩家的好友名额。"""
    for character_id, name in ((1, "火丸"), (5, "雪丸"), (9, "風丸"), (13, "光丸"), (17, "影丸")):
        row = catalog.get(character_id)
        if not row or row.get("resource_only") or "awake_param" not in row:
            continue
        user_id = f"helper-{character_id:02d}"
        with database.character.character_inventory_transaction(db, write=True) as tx:
            if tx.starter_state(user_id) is not None or tx.account_display_name(user_id):
                continue
            conn = tx._connection
            if not conn.create_save(user_id, character_id).rowcount:
                continue
            conn.add(tables.BuiltinHelpers(user_id))
            conn.add(tables.TutorialCompleted(user_id))
            _initialize_player(tx, user_id, character_id, catalog, name)
            tx.commit()


def has_inventory_or_formation(transaction, user_id):
    models = (tables.CharacterInstances, tables.CharacterFormation, tables.CharacterFormationTables)
    return any(transaction._connection.execute(
        select(model.user_id).where(model.user_id == user_id).limit(1)).fetchone() for model in models)


def initialize_starter_inventory(db, user_id, character):
    """由已有存档及模拟教程角色初始化，不覆盖现有库存或编队。"""
    data = encode_character(character)
    with database.character.character_inventory_transaction(db, write=True, auto_commit=True) as transaction:
        row = transaction.starter_character(user_id)
        if row is None:
            return None
        if transaction.starter_inventory_initialized(user_id):
            return True
        if row[0] != character["char_id"]:
            raise ValueError("starter character does not match save")
        if has_inventory_or_formation(transaction, user_id):
            raise InventoryConflict("character inventory already initialized")
        transaction.add_character(user_id, character["char_id"], character["serial_no"], data)
        transaction.initialize_starter_formation(user_id, character["char_id"], character["serial_no"])
        return True


def grant(db, user_id, character):
    """仅供服务内部授予已经准备好的实例，不提供客户端授予接口。"""
    data = encode_character(character)
    with database.character.character_inventory_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        transaction.add_character(user_id, character["char_id"], character["serial_no"], data)
        transaction.commit()
        return True


def save_formation(db, user_id, equip_tbl_id, tables):
    with database.character.character_inventory_transaction(db, write=True) as transaction:
        result = save_formation_in_transaction(transaction, user_id, equip_tbl_id, tables)
        if result:
            transaction.commit()
        return result


def home_party(db, user_id, catalog=None):
    return home_party_from_equipment(equip_data(db, user_id, catalog))


def from_stock(stock, catalog=None, *, acquired=()):
    owned = {character["char_id"] for character in stock}
    return from_ids(owned, acquired, catalog)
