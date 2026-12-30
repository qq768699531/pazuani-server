from sqlalchemy import delete, select

from . import core
from . import player_queries as queries
from . import tables
from .core import connect


def tutorial_pending(db, user_id):
    with connect(db) as connection:
        return connection.exists(tables.TutorialPending, user_id=user_id)


def is_tutorial_complete(db, user_id):
    with connect(db) as connection:
        return connection.exists(tables.TutorialCompleted, user_id=user_id)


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


def incoming_friend_request_count(db, user_id):
    with connect(db) as connection:
        row = connection.execute(queries.incoming(user_id)).fetchone()
    return row[0] if row is not None else None


def unopened_mail_count(db, user_id):
    with connect(db) as connection:
        row = connection.execute(queries.unread(user_id)).fetchone()
    return row[0] if row is not None else None


def record_story_played(db, user_id, adv_part_id, event_type):
    with core.transaction(db) as connection:
        row = connection.execute(queries.character(user_id)).fetchone()
        if row is None:
            return False
        connection.add(tables.StoryPlayed(user_id, adv_part_id, event_type), ignore=True)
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
        tables.StoryPlayed, tables.PlayerItems, tables.StarterSelections,
        tables.CommanderExperience, tables.PlayerHomeSettings, tables.TutorialResourceUses,
        tables.CharacterInstanceNodes, tables.StoredCharacters, tables.FriendIds,
        tables.TrainingRuns, tables.DrawSerials, tables.CharacterEncounters, tables.ActivityProgress,
        tables.LocalOrders, tables.BattleNodes, tables.BuiltinHelpers, tables.AdminMailDrafts,
    ):
        connection.remove(model, user_id=user_id)
    return connection.remove(tables.PlayerSaves, user_id=user_id).rowcount == 1


def save_exists(db, user_id):
    with connect(db) as connection:
        return connection.exists(tables.PlayerSaves, user_id=user_id)


def due_deletions(connection, now):
    model = tables.AccountDeletions
    statement = select(model.user_id).where(model.deadline <= now).order_by(model.deadline)
    return [user for user, in connection.execute(statement)]


def active_sessions(connection, user):
    device = tables.MobageDevices
    query = select(device.session_id).where(device.user_id == user, device.session_id.is_not(None))
    return [session for session, in connection.execute(query)]
