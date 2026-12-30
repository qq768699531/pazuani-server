from sqlalchemy import delete, select

from . import gift_store
from . import player_queries as queries
from . import tables
from .core import TUTORIAL_CLEAR, connect
from .inventory import inventory_transaction


BIG_BOSS_TICKET = 10
BIG_BOSS_TICKET_ICON = 54
BLACK_SCROLL = 22


def tutorial_pending(db, user_id):
    with connect(db) as connection:
        return connection.exists(tables.TutorialPending, user_id=user_id)


def is_tutorial_complete(db, user_id):
    with connect(db) as connection:
        return connection.exists(tables.TutorialCompleted, user_id=user_id)


def tutorial_status(db, user_id):
    with inventory_transaction(db) as tx:
        state = tx.tutorial_state(user_id)
    if not state:
        return {"progress": 0, "new_tutorial": False}
    pending, completed, _ = state
    return {"progress": TUTORIAL_CLEAR if completed else pending,
            "new_tutorial": pending is not None and not completed}


def update_tutorial_progress(db, user_id, progress):
    with inventory_transaction(db, write=True) as transaction:
        updated = transaction.advance_tutorial_progress(user_id, progress)
        if updated:
            transaction.commit()
        return updated


def update_tutorial_topics(db, user_id, seen):
    with inventory_transaction(db, write=True) as transaction:
        changed = transaction.add_tutorial_topics(user_id, seen)
        transaction.commit()
        return changed


def finish_first_play(db, user_id, tutorials):
    """Consume the first-play result and grant the scroll in one transaction."""
    from .activities import transaction

    with transaction(db) as tx:
        if not tx.save_exists(user_id):
            return False
        pending, complete, _ = tx.tutorial_state(user_id)
        if complete:
            return True
        run = tx.snapshot(user_id, "tutorial.battle")
        if pending != 8 or not run or run["replay"] or not run["settled"]:
            return False
        conn = tx.definition_connection()
        selection = conn.fetch(tables.StarterSelections, tables.StarterSelections.selection, user_id=user_id).fetchone()
        if not selection or not tutorials or selection[0] not in tutorials:
            raise LookupError("tutorial mapping unavailable")
        played = set(conn.fetch(
                        tables.StoryPlayed, tables.StoryPlayed.adv_part_id, tables.StoryPlayed.event_type,
                        order_by=(tables.StoryPlayed.event_type,), user_id=user_id))
        if not any(row["area_id"] == -1 and all((row["adv_part_id"], kind) in played for kind in (1, 2))
                   for row in tutorials[selection[0]]["stories"]):
            return False
        item = conn.fetch(tables.ItemMaster, item_id=BLACK_SCROLL).fetchone()
        if not item or item[1] != BLACK_SCROLL or not item[2].strip():
            raise LookupError("tutorial scroll unavailable")
        held = gift_store.item_balance(conn, user_id, BLACK_SCROLL)
        if held and (held[1] != BLACK_SCROLL or not 0 <= held[0] < 2**31 - 1):
            return False
        if not tx.advance_tutorial_progress(user_id, TUTORIAL_CLEAR):
            return False
        gift_store.put_item(conn, user_id, BLACK_SCROLL, (held[0] if held else 0) + 1, item[1:])
        return True


def tutorial_character(db, user_id):
    with connect(db) as connection:
        row = connection.execute(queries.character(user_id, pending=True)).fetchone()
    return row[0] if row else None


def supported_character(db, user_id):
    with connect(db) as connection:
        return supported_character_in_transaction(connection, user_id)


def supported_character_in_transaction(connection, user_id):
    row = connection.execute(queries.character(user_id)).fetchone()
    return row[0] if row else None


def starter_selection(db, user_id):
    with connect(db) as connection:
        row = connection.fetch(tables.StarterSelections, tables.StarterSelections.selection, user_id=user_id).fetchone()
    return None if row is None else row[0]


def items(db, user_id):
    with connect(db) as connection:
        rows = connection.execute(queries.items(user_id)).fetchall()
    if not rows:
        return None
    return [row for row in rows if row[0] is not None]


def played_story_events(db, user_id):
    with connect(db) as connection:
        return list(connection.fetch(
                        tables.StoryPlayed, tables.StoryPlayed.adv_part_id, tables.StoryPlayed.event_type,
                        order_by=(tables.StoryPlayed.event_type,), user_id=user_id))


def item_parameters(db, user_id, item_id):
    with connect(db) as connection:
        return connection.execute(queries.item_parameters(user_id, item_id)).fetchone()


def mypage_summary(reader, user_id):
    row = reader.execute(queries.tutorial_state(user_id, home=True)).fetchone()
    if row is None:
        return None
    mail, requests, stock, progress, complete, topics = row
    if progress is None:
        progress = TUTORIAL_CLEAR if complete else 0
    return {"new_mail_num": mail, "num_friend_request": requests, "numStockChara": stock,
            "saw_tutorial_topics": topics, "tutorial_step": progress, "new_tutorial": not complete}


def incoming_friend_request_count(db, user_id):
    with connect(db) as connection:
        row = connection.execute(queries.incoming(user_id)).fetchone()
    return row[0] if row is not None else None


def unopened_mail_count(db, user_id):
    with connect(db) as connection:
        row = connection.execute(queries.unread(user_id)).fetchone()
    return row[0] if row is not None else None


def record_story_played(db, user_id, adv_part_id, event_type):
    with connect(db) as connection:
        connection.begin(write=True)
        row = connection.execute(queries.character(user_id)).fetchone()
        if row is None:
            return False
        connection.add(tables.StoryPlayed(user_id, adv_part_id, event_type), ignore=True)
        connection.commit()
        return True


def delete_save_rows(connection, user_id):
    # 抽取明细由凭据定位，必须先于凭据删除。双向关系同时清理两端。
    connection.execute(delete(tables.GachaResultNodes).where(tables.GachaResultNodes.draw_id.in_(
        select(tables.GachaDraws.id).where(tables.GachaDraws.user_id == user_id))))
    connection.execute(delete(tables.ActivityGifts).where(
        (tables.ActivityGifts.sender == user_id) | (tables.ActivityGifts.recipient == user_id)))
    connection.execute(delete(tables.Friendships).where(
        (tables.Friendships.first_id == user_id) | (tables.Friendships.second_id == user_id)))
    connection.execute(delete(tables.PendingFriendRequests).where(
        (tables.PendingFriendRequests.recipient_id == user_id) | (tables.PendingFriendRequests.sender_id == user_id)))
    for model in (
        tables.MailRewards, tables.PlayerMail, tables.CharacterFormationSlots,
        tables.CharacterFormationTables, tables.CharacterFormation, tables.CharacterInventoryInitializations,
        tables.CharacterInstances, tables.CharacterSettings, tables.PlayerPreferences, tables.PlayerWallets,
        tables.PlayerRecovery, tables.GachaDraws, tables.EvolutionItems, tables.StoryGiftClaims,
        tables.RestaurantState, tables.TutorialPending, tables.TutorialCompleted, tables.TutorialTopics,
        tables.StoryPlayed, tables.PlayerItems, tables.TutorialBp, tables.TutorialBossResults,
        tables.TutorialMissionBattles, tables.TutorialMissionEnemies, tables.StarterSelections,
        tables.CommanderExperience, tables.PlayerHomeSettings, tables.TutorialResourceUses,
        tables.HomeStateMigrations, tables.CharacterInstanceNodes, tables.StoredCharacters, tables.FriendIds,
        tables.TrainingRuns, tables.DrawSerials, tables.CharacterEncounters, tables.ActivityProgress,
        tables.LocalOrders, tables.BattleNodes, tables.BuiltinHelpers, tables.AdminMailDrafts,
    ):
        connection.remove(model, user_id=user_id)
    return connection.remove(tables.PlayerSaves, user_id=user_id).rowcount == 1


def save_exists(db, user_id):
    with connect(db) as connection:
        return connection.fetch(tables.PlayerSaves, user_id=user_id).fetchone() is not None


def due_deletions(connection, now):
    model = tables.AccountDeletions
    statement = select(model.user_id).where(model.deadline <= now).order_by(model.deadline)
    return [user for user, in connection.execute(statement)]


def active_sessions(connection, user):
    device = tables.MobageDevices
    query = select(device.session_id).where(device.user_id == user, device.session_id.is_not(None))
    return [session for session, in connection.execute(query)]
