"""武将目录、玩家和库存的分页与关联查询。"""

from sqlalchemy import String, and_, cast, column, func, or_, select, table

from . import core, tables
from .card_queries import card_columns, same_card, stored
from .tables import (
    CharacterGraceCapabilities as Grace, CharacterInstanceNodes as Node, CharacterInstances as Card,
    CharacterModels, CharacterParameters as Parameters, Characters,
)


# avatar 和 portrait 是 Directus 管理的不可见虚拟列，不参与游戏表同步。
_FILES = table("directus_files", column("id"), column("storage"), column("type"), column("filename_disk"))


def image_links(db, keys):
    avatar, portrait = _FILES.alias("avatar_file"), _FILES.alias("portrait_file")
    query = (select(CharacterModels.id, CharacterModels.model_id, avatar.c.filename_disk, portrait.c.filename_disk)
            .select_from(CharacterModels)
            .join(avatar, and_(avatar.c.id == column("avatar"), avatar.c.storage == "local",
                               avatar.c.type == "image/png"))
            .join(portrait, and_(portrait.c.id == column("portrait"), portrait.c.storage == "local",
                                 portrait.c.type == "image/png"))
            .where(CharacterModels.id.in_(keys)))
    return db.execute(query).fetchall()


_DEFINITION = (Characters.name, Parameters.em_maxlv, Grace.max_slots)


def instance_page(db, user, page, size):
    # 分页以库存实例为单位，关联节点后再分页会截断实例。
    cards = (select(Card).where(Card.user_id == user).order_by(Card.char_id, Card.serial_no)
             .limit(size).offset((page - 1) * size).subquery())
    card = cards.c
    query = (select(*card_columns(card), *_DEFINITION).select_from(cards)
            .outerjoin(Node, same_card(card, Node)).outerjoin(Characters, Characters.id == card.char_id)
            .outerjoin(Parameters, Parameters.id == Characters.id).outerjoin(Grace, Grace.char_id == Characters.id)
            .order_by(card.char_id, card.serial_no, Node.node))
    return db.execute(query).fetchall()


def instance_definition(db, char_id):
    query = (select(*_DEFINITION).select_from(Characters)
             .outerjoin(Parameters, Parameters.id == Characters.id)
             .outerjoin(Grace, Grace.char_id == Characters.id).where(Characters.id == char_id))
    return db.execute(query).fetchone() or (None, None, None)


def owner_count(db, identifier):
    query = select(func.count(Card.user_id.distinct())).where(Card.char_id == identifier)
    return db.reader().execute(query).fetchone()[0]


def instance_count(db, user):
    return db.execute(select(func.count()).select_from(Card).where(Card.user_id == user)).fetchone()[0]


def formation_choices(db, user):
    query = (select(Card.char_id, Card.serial_no, Characters.name)
            .outerjoin(Characters, Characters.id == Card.char_id)
            .where(Card.user_id == user, ~stored(Card)).order_by(Card.char_id, Card.serial_no))
    return core.session(db).execute(query).fetchall()


def players(db, search, character_id, character_id_min, character_id_max, sort, desc, page, size):
    player = tables.PlayerSaves
    query = _range(select(player), player.character_id, character_id_min, character_id_max)
    if search:
        query = query.where(func.instr(func.lower(player.user_id), func.lower(search)) > 0)
    if character_id is not None:
        query = query.where(player.character_id == character_id)
    return _list_page(db, query, player, {"user_id", "character_id"}, sort, desc, page, size)


def _list_page(db, query, model, sorts, sort, desc, page, size):
    if sort not in sorts:
        raise ValueError("invalid sort")
    # 总数和当前页使用同一组筛选条件。即使页码越界，左连接也能返回总数。
    filtered = query.cte("filtered")
    key = filtered.c[sort]
    if sort == "name":
        key = func.lower(key)
    order = (key.desc() if desc else key, filtered.c[0])
    numbered = select(filtered, func.row_number().over(order_by=order).label("position")).cte("numbered")
    totals = select(func.count().label("total")).select_from(filtered).subquery()
    bounds = numbered.c.position.between((page - 1) * size + 1, page * size)
    statement = (select(totals.c.total, *(numbered.c[key] for key in filtered.c.keys()))
                 .select_from(totals).outerjoin(numbered, bounds).order_by(numbered.c.position))
    rows = db.execute(statement).fetchall()
    return rows[0][0], [model(*row[1:]) for row in rows if row[1] is not None]


def _range(query, column, low, high):
    if low is not None:
        query = query.where(column >= low)
    if high is not None:
        query = query.where(column <= high)
    return query


def _identity_match(c, search):
    number = search.strip().casefold().removeprefix("no.").strip()
    return or_(func.instr(func.lower(c.name), func.lower(search)) > 0,
               cast(c.id, String) == search, cast(c.collection_no, String) == number)


def identities(db, ids, search):
    c = tables.Characters
    condition = c.id.in_(ids) if ids is not None else _identity_match(c, search)
    return db.execute(select(c.id, c.name, c.collection_no).where(condition)).fetchall()


def characters(db, search, excluded, attribute, star_level, id_min, id_max, collection_no_min,
               collection_no_max, model, sort, desc, page, size):
    c, p, k = tables.Characters, tables.CharacterParameters, tables.CharacterSkills
    s, o, g = tables.Stars, tables.CharacterSpecialOverrides, tables.CharacterGraceCapabilities
    query = (select(c.id, c.name, c.star_id, s.star_level, p.em_attribute.label("attribute"),
                    k.special_id, k.skill_1, k.skill_2, k.skill_3, k.skill_4, o.geo,
                    o.attribute.label("special_attribute"), o.icon_id, o.effect_id, c.collection_no, g.max_slots)
             .select_from(c).join(p, p.id == c.id).join(k, k.id == c.id).outerjoin(s, s.star_id == c.star_id)
             .outerjoin(o, o.id == c.id).outerjoin(g, g.char_id == c.id))
    if search:
        query = query.where(_identity_match(c, search))
    if excluded:
        query = query.where(c.id.not_in(list(excluded)))
    if attribute is not None:
        query = query.where(p.em_attribute == attribute)
    if star_level is not None:
        query = query.where(s.star_level == star_level)
    query = _range(query, c.id, id_min, id_max)
    query = _range(query, c.collection_no, collection_no_min, collection_no_max)
    return _list_page(db, query, model, {"id", "name", "collection_no", "attribute", "star_level"},
                      sort, desc, page, size)


def has_history(db):
    sources = (tables.PlayerSaves, tables.CharacterInstances, tables.CharacterInstanceNodes,
               tables.CharacterSettings, tables.GachaDraws, tables.GachaResultNodes, tables.StarterSelections)
    slots = tables.CharacterFormationSlots
    query = select(or_(*(select(model).exists() for model in sources),
                      select(slots.char_id).where(slots.char_id.is_not(None)).exists()))
    return db.execute(query).fetchone()[0]


def orphaned_model(db, model, identifier):
    story, models = tables.StoryCharacters, tables.CharacterModels
    query = select(select(story.id).where(story.model_id == model).exists()
                  & ~select(models.id).where(models.id != identifier, models.model_id == model).exists())
    return db.execute(query).fetchone()[0]


def item_quantities(db, user, keys):
    item = tables.PlayerItems
    query = (select(item.item_id, item.num).where(item.user_id == user, item.item_id.in_(keys))
             .order_by(item.item_id))
    return dict(core.session(db).execute(query))


def player_items(db, user):
    item, master = tables.PlayerItems, tables.ItemMaster
    query = (select(item.item_id, func.coalesce(master.name, item.name), item.num).select_from(item)
            .outerjoin(master, and_(master.item_id == item.item_id, master.use_item_id == item.use_item_id))
            .where(item.user_id == user).order_by(item.item_id).limit(200))
    return db.execute(query).fetchall()


def resource_ids(path, kind):
    model, special = tables.CharacterModels.model_id, tables.SpecialTypes.type_index
    statement = {"model": select(model).where(model.between(1, 2147483647)).distinct(),
                 "special": select(special + 1).where(special.between(0, 19))}[kind]
    with core.connect(path) as db:
        return {row[0] for row in db.execute(statement)}
