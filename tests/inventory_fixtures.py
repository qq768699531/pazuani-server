"""为库存和助战测试准备已有存档。"""

from sqlalchemy import select

from database import core
from database.character import CharacterInventoryTransaction
from database import tables
from game.character_collection import from_ids
from game.character_inventory import (
    add_character, initialize_starter_formation, InventoryConflict, _initialize_player, encode_character, equip_data, home_party_from_equipment,
    save_formation_in_transaction,
)


def initialize_helpers(db, catalog):
    """五系助战各有独立存档，不占用真实玩家的好友名额。"""
    for character_id, name in ((1, "火丸"), (5, "雪丸"), (9, "風丸"), (13, "光丸"), (17, "影丸")):
        row = catalog.get(character_id)
        if not row or row.get("resource_only") or "awake_param" not in row:
            continue
        user_id = f"helper-{character_id:02d}"
        with core.transaction(db, CharacterInventoryTransaction) as tx:
            if tx.starter_state(user_id) is not None or tx.account_display_name(user_id):
                continue
            conn = tx.connection
            if not conn.create_save(user_id, character_id).rowcount:
                continue
            conn.add(tables.BuiltinHelpers(user_id))
            conn.add(tables.TutorialCompleted(user_id))
            _initialize_player(tx, user_id, character_id, catalog, name)


def has_inventory_or_formation(transaction, user_id):
    models = (tables.CharacterInstances, tables.CharacterFormation, tables.CharacterFormationTables)
    return any(transaction.connection.execute(
        select(model.user_id).where(model.user_id == user_id).limit(1)).fetchone() for model in models)


def initialize_starter_inventory(db, user_id, character):
    """由已有存档及模拟教程角色初始化，不覆盖现有库存或编队。"""
    data = encode_character(character)
    with core.transaction(db, CharacterInventoryTransaction) as transaction:
        row = transaction.starter_character(user_id)
        if row is None:
            return None
        if transaction.starter_inventory_initialized(user_id):
            return True
        if row[0] != character["char_id"]:
            raise ValueError("starter character does not match save")
        if has_inventory_or_formation(transaction, user_id):
            raise InventoryConflict("character inventory already initialized")
        add_character(transaction, user_id, character["char_id"], character["serial_no"], data)
        initialize_starter_formation(transaction, user_id, character["char_id"], character["serial_no"])
        return True


def grant(db, user_id, character):
    """仅供服务内部授予已经准备好的实例，不提供客户端授予接口。"""
    data = encode_character(character)
    with core.transaction(db, CharacterInventoryTransaction) as transaction:
        if not transaction.save_exists(user_id):
            return None
        add_character(transaction, user_id, character["char_id"], character["serial_no"], data)
        return True


def save_formation(db, user_id, equip_tbl_id, tables):
    with core.transaction(db, CharacterInventoryTransaction) as transaction:
        return save_formation_in_transaction(transaction, user_id, equip_tbl_id, tables)


def home_party(db, user_id, catalog=None):
    return home_party_from_equipment(equip_data(db, user_id, catalog))


def from_stock(stock, catalog=None, *, acquired=()):
    owned = {character["char_id"] for character in stock}
    return from_ids(owned, acquired, catalog)
