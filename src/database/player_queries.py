"""存档、教程和首页共用的查询。"""

from sqlalchemy import and_, func, literal, or_, select, true
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.orm import aliased

from .card_queries import stock_count
from .tables import (
    FriendIds, Friendships, ItemMaster as Master, PendingFriendRequests as Request,
    PlayerHomeSettings, PlayerItems as Item, PlayerMail as Mail, PlayerPreferences as Pref,
    PlayerSaves as Save, PlayerWallets, TutorialBossResults as Boss, TutorialBp as Bp,
    TutorialCompleted as Done, TutorialMissionBattles as Mission, TutorialPending as Pending,
    TutorialResourceUses as Uses, TutorialTopics as Topics,
)


def preferences(user):
    return (select(*(func.coalesce(column, 0) for column in Pref.__table__.columns if not column.primary_key))
            .select_from(Save).outerjoin(Pref, Pref.user_id == Save.user_id).where(Save.user_id == user))


def balance(user):
    wallet = PlayerWallets
    return (select(func.coalesce(wallet.money, 0), func.coalesce(wallet.anitama, 0)).select_from(Save)
            .outerjoin(wallet, wallet.user_id == Save.user_id).where(Save.user_id == user))


def _supported():
    return (select(Pending.user_id).where(Pending.user_id == Save.user_id).exists()
            | select(Done.user_id).where(Done.user_id == Save.user_id).exists())


def character(user, *, pending=False):
    query = select(Save.character_id).where(Save.user_id == user)
    return query.join(Pending, Pending.user_id == Save.user_id) if pending else query.where(_supported())


def tutorial_bp(user, *, complete=False, consume=False):
    remaining = func.coalesce(Bp.remaining, 1)
    query = select(remaining).select_from(Save).where(Save.user_id == user)
    if complete:
        query = query.join(Done, Done.user_id == Save.user_id)
    elif consume:
        query = query.add_columns(func.coalesce(Bp.consumed, 0)).join(Pending, Pending.user_id == Save.user_id)
    else:
        query = query.where(_supported())
    return query.outerjoin(Bp, Bp.user_id == Save.user_id)


def boss_result(user):
    return (select(Boss.damage, Boss.medal_boost_rate, Boss.remaining_bp, Bp.remaining, Bp.consumed)
            .select_from(Pending).join(Save, Save.user_id == Pending.user_id)
            .join(Bp, Bp.user_id == Save.user_id).outerjoin(Boss, Boss.user_id == Save.user_id)
            .where(Save.user_id == user))


def mission_result(user):
    cleared = select(Boss.user_id).where(Boss.user_id == Pending.user_id).exists()
    used = select(Uses.user_id).where(Uses.user_id == Pending.user_id, Uses.damage.is_not(None)).exists()
    return (select(Mission.user_id).select_from(Pending).outerjoin(Mission, Mission.user_id == Pending.user_id)
            .where(Pending.user_id == user, cleared | used))


def topics(user):
    return (select(func.coalesce(Topics.seen, 0)).select_from(Save)
            .outerjoin(Topics, Topics.user_id == Save.user_id).where(Save.user_id == user))


def add_topics(user, seen):
    stmt = insert(Topics.__table__).from_select(
        ["user_id", "seen"], select(Save.user_id, literal(seen)).where(Save.user_id == user))
    return stmt.on_duplicate_key_update(seen=Topics.seen.bitwise_or(stmt.inserted.seen))


def item_fields():
    return tuple(func.coalesce(master, held) for master, held in (
        (Master.name, Item.name), (Master.txt, Item.txt), (Master.ctgry_id, Item.ctgry_id), (Master.icon_id, Item.icon_id)))


def items(user):
    return (select(Item.item_id, Item.num, Item.use_item_id, *item_fields()).select_from(Save)
            .outerjoin(Item, Item.user_id == Save.user_id)
            .outerjoin(Master, and_(Master.item_id == Item.item_id, Master.use_item_id == Item.use_item_id))
            .where(Save.user_id == user).order_by(Item.item_id))


def item_parameters(user, item):
    return (select(func.coalesce(Item.use_item_id, Master.use_item_id), *item_fields()).select_from(Save)
            .outerjoin(Item, and_(Item.user_id == Save.user_id, Item.item_id == item))
            .outerjoin(Master, and_(Master.item_id == item, or_(Item.item_id.is_(None), Master.use_item_id == Item.use_item_id)))
            .where(Save.user_id == user))


def _incoming():
    return select(func.count()).select_from(Request).where(Request.recipient_id == Save.user_id).scalar_subquery()


def incoming(user):
    return select(_incoming()).select_from(Save).where(Save.user_id == user)


def unread(user):
    return (select(func.count(Mail.uid)).select_from(Save)
            .outerjoin(Mail, and_(Mail.user_id == Save.user_id, Mail.opened == 0))
            .where(Save.user_id == user).group_by(Save.user_id))


def tutorial_state(user, *, home=False):
    columns = []
    if home:
        mail = select(func.count()).select_from(Mail).where(Mail.user_id == Save.user_id, Mail.opened == 0)
        columns = [mail.scalar_subquery(), _incoming(), stock_count(Save.user_id).scalar_subquery()]
    return (select(*columns, Pending.progress, Done.user_id.is_not(None), func.coalesce(Topics.seen, 0))
            .select_from(Save).outerjoin(Pending, Pending.user_id == Save.user_id)
            .outerjoin(Done, Done.user_id == Save.user_id).outerjoin(Topics, Topics.user_id == Save.user_id)
            .where(Save.user_id == user))


def request(recipient, sender):
    target, source = aliased(Save), aliased(Save)
    pair = (select(target.user_id, source.user_id).join_from(target, source, target.user_id != source.user_id)
            .where(target.user_id == recipient, source.user_id == sender))
    return insert(Request.__table__).prefix_with("IGNORE").from_select(["recipient_id", "sender_id"], pair)


def friendships(user):
    f = Friendships
    return (select(f.second_id.label("other_id"), f.since).where(f.first_id == user)
            .union_all(select(f.first_id, f.since).where(f.second_id == user)).subquery())


def friend_data(user):
    home, friends = PlayerHomeSettings, friendships(user).c
    flags = (Pref.rem_gacha, Pref.rem_gacha_10, Pref.rem_gacha_boss, Pref.rem_battle,
             Pref.rem_friend, Pref.rem_help, Pref.rem_evo)
    return (select(home.display_name, friends.other_id, FriendIds.public_id, *(func.coalesce(f, 0) for f in flags))
            .select_from(home).outerjoin(friends.other_id.table, true())
            .outerjoin(Save, Save.user_id == friends.other_id).outerjoin(FriendIds, FriendIds.user_id == Save.user_id)
            .outerjoin(Pref, Pref.user_id == Save.user_id).where(home.user_id == user)
            .order_by(friends.since, friends.other_id))
