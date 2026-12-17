"""共享测试数据准备。"""

import database
from pathlib import Path
import database.core
import database.definitions
import database.inventory
import database.player
from database.paths import DatabasePaths


def two_databases(directory):
    path = Path(directory)
    paths = DatabasePaths(path / "users.sqlite", path / "definitions.sqlite")
    database.definitions.initialize(paths.definitions)
    database.core.initialize_user_database(paths.users)
    return paths


def create_saves(path, saves):
    database.player.initialize_saves(path)
    for user_id, character_id in saves:
        database.player.create_save(path, user_id, character_id)


def insert_wallet(path, user_id, money, anitama):
    with database.inventory.inventory_transaction(path, write=True) as transaction:
        transaction.create_wallet(user_id, money, anitama)
        transaction.commit()


def insert_evolution_item(path, user_id, item_id, count, timestamp, properties):
    with database.inventory.inventory_transaction(path, write=True) as transaction:
        transaction.add_gift_item(user_id, item_id, count, timestamp, properties)
        transaction.commit()


def update_wallet(path, user_id, money, anitama):
    with database.inventory.inventory_transaction(path, write=True) as transaction:
        transaction.update_wallet_balance(user_id, money, anitama)
        transaction.commit()
