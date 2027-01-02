"""存档、教程和首页共用的查询。"""

from sqlalchemy import and_, func, literal, or_, select, true
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.orm import aliased

from . import core
from .card_queries import stock_count
from .tables import (
    FriendIds, Friendships, ItemMaster as Master, PendingFriendRequests as Request,
    PlayerHomeSettings, PlayerItems as Item, PlayerMail as Mail, PlayerPreferences as Pref,
    PlayerSaves as Save, PlayerWallets,
    TutorialCompleted as Done, TutorialPending as Pending,
    TutorialTopics as Topics, StarterSelections, StoryPlayed,
)


def operator_players(db, term, limit):
    home = PlayerHomeSettings
    exact = Save.user_id == term
    query = (select(Save.user_id, home.display_name, Save.character_id).select_from(Save)
             .outerjoin(home, home.user_id == Save.user_id)
             .where(or_(exact, home.display_name.contains(term, autoescape=True)))
             .order_by(exact.desc(), Save.user_id).limit(limit))
    return db.execute(query).fetchall()


def item_quantities(db, user):
    return dict(core.session(db).fetch(Item, Item.item_id, Item.num, user_id=user).fetchall())


def preferences(db, user):
    query = (select(*(column for column in Pref.__table__.columns if not column.primary_key))
            .select_from(Save).outerjoin(Pref, Pref.user_id == Save.user_id).where(Save.user_id == user))
    return db.execute(query).fetchone()


def balance(db, user):
    wallet = PlayerWallets
    query = (select(wallet.money, wallet.anitama).select_from(Save)
            .outerjoin(wallet, wallet.user_id == Save.user_id).where(Save.user_id == user))
    return db.execute(query).fetchone()


def character_state(db, user):
    pending = select(Pending.user_id).where(Pending.user_id == Save.user_id).exists()
    completed = select(Done.user_id).where(Done.user_id == Save.user_id).exists()
    query = select(Save.character_id, pending, completed).where(Save.user_id == user)
    return core.session(db).execute(query).fetchone()


def add_topics(db, user, seen):
    stmt = insert(Topics.__table__).from_select(
        ["user_id", "seen"], select(Save.user_id, literal(seen)).where(Save.user_id == user))
    query = stmt.on_duplicate_key_update(seen=Topics.seen.bitwise_or(stmt.inserted.seen))
    return core.session(db).execute(query).rowcount > 0


def item_fields():
    return tuple(func.coalesce(master, held) for master, held in (
        (Master.name, Item.name), (Master.txt, Item.txt), (Master.ctgry_id, Item.ctgry_id), (Master.icon_id, Item.icon_id)))


def items(db, user):
    query = (select(Item.item_id, Item.num, Item.use_item_id, *item_fields()).select_from(Save)
            .outerjoin(Item, Item.user_id == Save.user_id)
            .outerjoin(Master, and_(Master.item_id == Item.item_id, Master.use_item_id == Item.use_item_id))
            .where(Save.user_id == user).order_by(Item.item_id))
    return db.execute(query).fetchall()


def item_parameters(db, user, item):
    query = (select(func.coalesce(Item.use_item_id, Master.use_item_id), *item_fields()).select_from(Save)
            .outerjoin(Item, and_(Item.user_id == Save.user_id, Item.item_id == item))
            .outerjoin(Master, and_(Master.item_id == item, or_(Item.item_id.is_(None), Master.use_item_id == Item.use_item_id)))
            .where(Save.user_id == user))
    return db.execute(query).fetchone()


def _incoming():
    return select(func.count()).select_from(Request).where(Request.recipient_id == Save.user_id).scalar_subquery()


def incoming(db, user):
    query = select(_incoming()).select_from(Save).where(Save.user_id == user)
    row = db.execute(query).fetchone()
    return row[0] if row else None


def unread(db, user):
    query = (select(func.count(Mail.uid)).select_from(Save)
            .outerjoin(Mail, and_(Mail.user_id == Save.user_id, Mail.opened == 0))
            .where(Save.user_id == user).group_by(Save.user_id))
    row = db.execute(query).fetchone()
    return row[0] if row else None


def tutorial_state(db, user, *, home=False):
    columns = []
    if home:
        mail = select(func.count()).select_from(Mail).where(Mail.user_id == Save.user_id, Mail.opened == 0)
        columns = [mail.scalar_subquery(), _incoming(), stock_count(Save.user_id).scalar_subquery()]
    query = (select(*columns, Pending.progress, Done.user_id.is_not(None), func.coalesce(Topics.seen, 0))
            .select_from(Save).outerjoin(Pending, Pending.user_id == Save.user_id)
            .outerjoin(Done, Done.user_id == Save.user_id).outerjoin(Topics, Topics.user_id == Save.user_id)
            .where(Save.user_id == user))
    return core.session(db).execute(query).fetchone()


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
    return (select(home.display_name, friends.other_id, FriendIds.public_id, *flags)
            .select_from(home).outerjoin(friends.other_id.table, true())
            .outerjoin(Save, Save.user_id == friends.other_id).outerjoin(FriendIds, FriendIds.user_id == Save.user_id)
            .outerjoin(Pref, Pref.user_id == Save.user_id).where(home.user_id == user)
            .order_by(friends.since, friends.other_id))


def save_exists(db, user):
    return core.session(db).exists(Save, user_id=user)


def player_save(db, user):
    return db.get(Save, user_id=user)


def tutorial_completed(db, user):
    return core.session(db).exists(Done, user_id=user)


def starter_selection(db, user):
    row = core.session(db).fetch(StarterSelections, StarterSelections.selection, user_id=user).fetchone()
    return row[0] if row else None


def played_story_events(db, user):
    return list(core.session(db).fetch(StoryPlayed, StoryPlayed.adv_part_id, StoryPlayed.event_type,
                         order_by=(StoryPlayed.event_type,), user_id=user))


def record_story(db, user, part, event):
    db.add(StoryPlayed(user, part, event), ignore=True)


PREFERENCE_FIELDS = tuple(name for name in Pref.columns() if name != "user_id")


def stored_preferences(db, user):
    return core.session(db).get(Pref, user_id=user)


def save_preferences(db, user, changes):
    core.session(db).sync(Pref(user, **changes), only=tuple(getattr(Pref, key) for key in changes))


def update_item_quantities(db, user, quantities):
    core.session(db).change_many(Item, (Item.num,), [(quantity, user, key) for key, quantity in sorted(quantities.items())])
