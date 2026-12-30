from sqlalchemy import delete, select

from . import core, tables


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


def due_deletions(connection, now):
    model = tables.AccountDeletions
    statement = select(model.user_id).where(model.deadline <= now).order_by(model.deadline)
    return [user for user, in connection.execute(statement)]


def active_sessions(connection, user):
    device = tables.MobageDevices
    query = select(device.session_id).where(device.user_id == user, device.session_id.is_not(None))
    return [session for session, in connection.execute(query)]


def profiles(db, keys):
    account, home, save = tables.AccountDisplayNames, tables.PlayerHomeSettings, tables.PlayerSaves
    users = (select(account.user_id).where(account.user_id.in_(keys))
             .union(select(home.user_id).where(home.user_id.in_(keys))).subquery())
    user = users.c.user_id
    query = (select(user, account.display_name, home.display_name, save.user_id.is_not(None))
             .select_from(users).outerjoin(account, account.user_id == user)
             .outerjoin(home, home.user_id == user).outerjoin(save, save.user_id == user))
    return core.session(db).execute(query).fetchall()


def deadline(db, user):
    row = db.get(tables.AccountDeletions, user_id=user)
    return row.deadline if row else None


def schedule_deletion(db, user, deadline):
    db.add(tables.AccountDeletions(user, deadline))


def clear_deletion(db, user, deadline):
    db.remove(tables.AccountDeletions, user_id=user, deadline=deadline)


def delete_account(db, user, deadline):
    delete_save_rows(db, user)
    db.remove(tables.MobageDevices, user_id=user)
    db.remove(tables.AccountDisplayNames, user_id=user)
    db.remove(tables.MobageAccounts, user_id=int(user))
    clear_deletion(db, user, deadline)


def device_user(db, device):
    row = db.get(tables.MobageDevices, device_id=device)
    return row.user_id if row else None


def ensure_account(tx, user_id):
    core.session(tx).add(tables.MobageAccounts(user_id), ignore=True)
