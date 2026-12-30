"""直接构造测试所需的存档、教程状态和背包。"""

from game import mobage_account
from sqlalchemy import func, select
from sqlalchemy.dialects.mysql import insert

from database import player_queries as queries, tables
from database.core import require_save, connect
from database.accounts import delete_save_rows
from game.tutorial import tutorial_status
from database.tables import (
    PlayerItems as Item, PlayerSaves as Save,
    TutorialTopics as Topics,
)


def _topics(user):
    return (select(func.coalesce(Topics.seen, 0)).select_from(Save)
            .outerjoin(Topics, Topics.user_id == Save.user_id).where(Save.user_id == user))


def tutorial_progress(db, user_id):
    return tutorial_status(db, user_id)["progress"]


def tutorial_topics(db, user_id):
    with connect(db) as connection:
        row = connection.execute(_topics(user_id)).fetchone()
        return None if row is None else row[0]


def mark_tutorial_complete(db, user_id):
    """将待教程存档原子切换为完成状态，允许重复提交。"""
    with connect(db) as connection:
        connection.begin(write=True)
        if connection.exists(tables.TutorialCompleted, user_id=user_id):
            return True
        if not connection.exists(tables.TutorialPending, user_id=user_id):
            return False
        connection.add(tables.TutorialCompleted(user_id))
        connection.remove(tables.TutorialPending, user_id=user_id)
        connection.commit()
        return True


def put_item(db, user_id, item_id, num, use_item_id, name, txt, ctgry_id, icon_id):
    with connect(db) as connection:
        connection.begin(write=True)
        require_save(connection, user_id)
        connection.sync(tables.PlayerItems(user_id, item_id, num, use_item_id, name, txt, ctgry_id, icon_id))
        connection.commit()


def set_item_quantity(db, user_id, item_id, num):
    with connect(db) as connection:
        connection.change(tables.PlayerItems, dict(num=num), user_id=user_id, item_id=item_id)
        connection.commit()


def add_pending_friend_request(db, sender_id, recipient_id):
    with connect(db) as connection:
        added = connection.execute(queries.request(recipient_id, sender_id))
        connection.commit()
        return added.rowcount == 1


def create_save(db, user_id, character_id):
    with connect(db) as connection:
        mobage_account.ensure_account(connection, user_id)
        created = connection.create_save(user_id, character_id)
        if created.rowcount:
            connection.add(tables.TutorialPending(user_id))
        connection.commit()


def delete_save(db, user_id):
    with connect(db) as connection:
        connection.begin(write=True)
        deleted = delete_save_rows(connection, user_id)
        connection.commit()
        return deleted


def grant_item(tx, user, kind, name, count, icon):
    conn = tx.connection
    held = conn.execute(select(Item.num, Item.use_item_id).where(
        Item.user_id == user, Item.item_id == kind).with_for_update()).fetchone()
    if held and (held[1] != kind or held[0] + count > 2147483647):
        raise LookupError("incompatible item or quantity")
    grant = insert(Item.__table__).values(user_id=user, item_id=kind, num=count, use_item_id=kind,
                                          name=name, txt=name, ctgry_id=1, icon_id=icon)
    if not conn.execute(grant.on_duplicate_key_update(num=Item.num + grant.inserted.num)).rowcount:
        raise LookupError("incompatible item or quantity")


def remove_wallet(transaction, user_id):
    transaction.connection.remove(tables.PlayerWallets, user_id=user_id)
