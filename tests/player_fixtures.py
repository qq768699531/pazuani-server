"""直接构造测试所需的存档、教程状态和背包。"""

from sqlalchemy import func, select
from sqlalchemy.dialects.mysql import insert

from database import player_queries as queries, tables
from database.core import _require_save, connect
from database.player import delete_save_rows, tutorial_status
from database.tables import (
    PlayerItems as Item, PlayerSaves as Save, TutorialBossResults as Boss, TutorialBp as Bp,
    TutorialMissionBattles as Mission, TutorialPending as Pending, TutorialResourceUses as Uses,
    TutorialTopics as Topics,
)


MISSION_COUNTERS = (
    "max_chain_num", "sp_attack_num", "enemy_dead_num",
    "delete_block_fire_num", "delete_block_ice_num", "delete_block_storm_num",
    "delete_block_holy_num", "delete_block_magic_num", "delete_block_life_num",
)


def _pending_bp(user):
    return (select(func.coalesce(Bp.remaining, 1), func.coalesce(Bp.consumed, 0))
            .select_from(Save).join(Pending, Pending.user_id == Save.user_id)
            .outerjoin(Bp, Bp.user_id == Save.user_id).where(Save.user_id == user))


def _boss_result(user):
    return (select(Boss.damage, Boss.medal_boost_rate, Boss.remaining_bp, Bp.remaining, Bp.consumed)
            .select_from(Pending).join(Save, Save.user_id == Pending.user_id)
            .join(Bp, Bp.user_id == Save.user_id).outerjoin(Boss, Boss.user_id == Save.user_id)
            .where(Save.user_id == user))


def _mission_result(user):
    cleared = select(Boss.user_id).where(Boss.user_id == Pending.user_id).exists()
    used = select(Uses.user_id).where(Uses.user_id == Pending.user_id, Uses.damage.is_not(None)).exists()
    return (select(Mission.user_id).select_from(Pending).outerjoin(Mission, Mission.user_id == Pending.user_id)
            .where(Pending.user_id == user, cleared | used))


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
        row = connection.execute(queries.character(user_id, pending=True)).fetchone()
        if row is None:
            return False
        connection.add(tables.TutorialCompleted(user_id))
        connection.remove(tables.TutorialPending, user_id=user_id)
        connection.commit()
        return True


def put_item(db, user_id, item_id, num, use_item_id, name, txt, ctgry_id, icon_id):
    with connect(db) as connection:
        connection.begin(write=True)
        _require_save(connection, user_id)
        connection.sync(tables.PlayerItems(user_id, item_id, num, use_item_id, name, txt, ctgry_id, icon_id))
        connection.commit()


def set_item_quantity(db, user_id, item_id, num):
    with connect(db) as connection:
        connection.change(tables.PlayerItems, dict(num=num), user_id=user_id, item_id=item_id)
        connection.commit()


def _mission_battle_parameters(connection, user_id):
    row = connection.fetch(
              tables.TutorialMissionBattles, tables.TutorialMissionBattles.max_chain_num,
              tables.TutorialMissionBattles.sp_attack_num, tables.TutorialMissionBattles.enemy_dead_num,
              tables.TutorialMissionBattles.delete_block_fire_num,
              tables.TutorialMissionBattles.delete_block_ice_num,
              tables.TutorialMissionBattles.delete_block_storm_num,
              tables.TutorialMissionBattles.delete_block_holy_num,
              tables.TutorialMissionBattles.delete_block_magic_num,
              tables.TutorialMissionBattles.delete_block_life_num, user_id=user_id).fetchone()
    if row is None:
        return None
    result = dict(zip(MISSION_COUNTERS, row))
    result["defeat_enemy_array"] = [row[0] for row in connection.fetch(
                        tables.TutorialMissionEnemies, tables.TutorialMissionEnemies.enemy,
                        order_by=(tables.TutorialMissionEnemies.position,), user_id=user_id)]
    return result


def mission_battle_parameters(db, user_id):
    with connect(db) as connection:
        return _mission_battle_parameters(connection, user_id)


def add_pending_friend_request(db, sender_id, recipient_id):
    with connect(db) as connection:
        added = connection.execute(queries.request(recipient_id, sender_id))
        connection.commit()
        return added.rowcount == 1


def set_tutorial_bp(db, user_id, remaining, consumed):
    with connect(db) as connection:
        connection.begin(write=True)
        _require_save(connection, user_id)
        connection.sync(tables.TutorialBp(user_id, remaining, consumed))
        connection.commit()


def consume_tutorial_bp(db, user_id):
    with connect(db) as connection:
        connection.begin(write=True)
        row = connection.execute(_pending_bp(user_id)).fetchone()
        if row is None or (row[0] < 1 and not row[1]):
            return False
        if not row[1]:
            connection.sync(tables.TutorialBp(user_id, 0, 1))
        connection.commit()
        return True


def record_tutorial_boss_result(db, user_id, damage, rate):
    with connect(db) as connection:
        connection.begin(write=True)
        row = connection.execute(_boss_result(user_id)).fetchone()
        if row is None or not row[4]:
            return None
        if row[0] is not None:
            return row[2] if row[0] == damage and row[1] == rate else None
        connection.add(tables.TutorialBossResults(user_id, damage, rate, row[3]))
        connection.commit()
        return row[3]


def record_tutorial_mission_battle(db, user_id, parameters):
    with connect(db) as connection:
        connection.begin(write=True)
        row = connection.execute(_mission_result(user_id)).fetchone()
        if row is None:
            return False
        if row[0] is not None:
            return _mission_battle_parameters(connection, user_id) == parameters
        connection.add(tables.TutorialMissionBattles(user_id, *(parameters[key] for key in MISSION_COUNTERS)))
        connection.add_all(tables.TutorialMissionEnemies(user_id, position, enemy)
                           for position, enemy in enumerate(parameters["defeat_enemy_array"]))
        connection.commit()
        return True


def create_save(db, user_id, character_id):
    with connect(db) as connection:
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
    conn = tx._connection
    held = conn.execute(select(Item.num, Item.use_item_id).where(
        Item.user_id == user, Item.item_id == kind).with_for_update()).fetchone()
    if held and (held[1] != kind or held[0] + count > 2147483647):
        raise LookupError("incompatible item or quantity")
    grant = insert(Item.__table__).values(user_id=user, item_id=kind, num=count, use_item_id=kind,
                                          name=name, txt=name, ctgry_id=1, icon_id=icon)
    if not conn.execute(grant.on_duplicate_key_update(num=Item.num + grant.inserted.num)).rowcount:
        raise LookupError("incompatible item or quantity")


def remove_wallet(transaction, user_id):
    transaction._connection.remove(tables.PlayerWallets, user_id=user_id)


def home_migration(transaction, user_id):
    row = transaction._connection.fetch(
              tables.HomeStateMigrations, tables.HomeStateMigrations.snapshot_hash, user_id=user_id).fetchone()
    return None if row is None else row[0]


def record_home_migration(transaction, user_id, snapshot_hash):
    transaction._connection.add(tables.HomeStateMigrations(user_id, snapshot_hash))
