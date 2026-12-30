"""库存、编队和战斗共用的实例标识与查询。"""

from sqlalchemy import Integer, and_, case, cast, func, select
from sqlalchemy.orm import aliased

from .tables import (
    CharacterFormation as Formation, CharacterFormationSlots as Slot, CharacterFormationTables as Team,
    CharacterInstanceNodes as Node, CharacterInstances as Card, CharacterSettings, DrawSerials, PlayerSaves,
    RestaurantState, StarterSelections, StoredCharacters,
)


def same_card(left, right):
    return and_(left.user_id == right.user_id, left.char_id == right.char_id, left.serial_no == right.serial_no)


def stored(card):
    return select(StoredCharacters.user_id).where(same_card(StoredCharacters, card)).exists()


def inventory_serials(user, character):
    last = (select(DrawSerials.last_serial)
            .where(DrawSerials.user_id == user, DrawSerials.char_id == character).scalar_subquery())
    latest = func.max(case((Card.char_id == character, Card.serial_no)))
    return select(func.count(), latest, last).select_from(Card).where(Card.user_id == user)


def stock_count(user):
    return select(func.count()).select_from(Card).where(Card.user_id == user, ~stored(Card))


def formation_slot(user, table, position):
    return and_(Slot.user_id == user, Slot.tbl_id == table, Slot.position == position)


def settings(db, user, character, serial, leader):
    save, flags = PlayerSaves, CharacterSettings
    chosen = select(StarterSelections.selection).where(StarterSelections.user_id == save.user_id).exists()
    drawn = select(DrawSerials.last_serial).where(DrawSerials.user_id == save.user_id,
                                                  DrawSerials.char_id == save.character_id).exists()
    owned = select(Card.char_id).where(Card.user_id == save.user_id, Card.char_id == character,
                                       Card.serial_no == serial).exists()
    query = (select(save.character_id, chosen, drawn, owned, func.coalesce(flags.auto_sell, 0),
                   func.coalesce(flags.auto_awake, 0), func.coalesce(flags.is_high_resolution, 0),
                   func.coalesce(RestaurantState.manpuku_rate, 0), Slot.char_id, Slot.serial_no)
            .select_from(save).outerjoin(Slot, formation_slot(save.user_id, *leader))
            .outerjoin(flags, and_(flags.user_id == save.user_id, flags.char_id == character))
            .outerjoin(RestaurantState, RestaurantState.user_id == save.user_id).where(save.user_id == user))
    return db.execute(query).fetchone()


def card_columns(card):
    return (card.char_id, card.serial_no, card.lv, card.exp,
            Node.node, Node.parent, Node.field, Node.kind, Node.value)


def stock(user, in_storage):
    return (select(*card_columns(Card)).select_from(Card).outerjoin(Node, same_card(Card, Node))
            .where(Card.user_id == user, stored(Card) if in_storage else ~stored(Card))
            .order_by(Card.char_id, Card.serial_no, Node.node))


def slots(user):
    return (select(Team.tbl_id, Slot.position, Slot.char_id, Slot.serial_no).select_from(Team)
            .outerjoin(Slot, and_(Slot.user_id == Team.user_id, Slot.tbl_id == Team.tbl_id))
            .where(Team.user_id == user).order_by(Team.tbl_id, Slot.position))


def formation_cards(user):
    # 同一实例可在多个编队中出现。先去重，再按主键读实例和节点。
    assigned = (select(Slot.user_id, Slot.char_id, Slot.serial_no)
                .where(Slot.user_id == user, Slot.char_id.is_not(None)).distinct().subquery())
    return (select(*card_columns(Card)).prefix_with("STRAIGHT_JOIN", dialect="mysql")
            .select_from(assigned).join(Card, same_card(assigned.c, Card)).outerjoin(Node, same_card(Card, Node))
            .with_hint(Card, "FORCE INDEX (PRIMARY)", dialect_name="mysql")
            .with_hint(Node, "FORCE INDEX (PRIMARY)", dialect_name="mysql")
            .order_by(Card.char_id, Card.serial_no, Node.node))


def _party(size, *columns):
    return (select(*columns).select_from(Formation)
            .join(Slot, and_(Slot.user_id == Formation.user_id, Slot.tbl_id == Formation.equip_tbl_id))
            .where(Slot.position.between(0, size - 1), ~stored(Slot)))


def _child(parent, node):
    return and_(same_card(parent, node), node.parent == parent.node)


def members(user, size):
    level = aliased(Node)
    awake = (select(cast(level.value, Integer)).select_from(Node).join(level, _child(Node, level))
             .where(same_card(Node, Slot), Node.parent == 0, Node.field == "awake_param",
                    level.field == "lv", level.kind == "integer").correlate(Slot).scalar_subquery())
    return (_party(size, Slot.char_id, func.coalesce(awake, 0)).join(Card, same_card(Card, Slot))
            .where(Formation.user_id == user).order_by(Slot.position))


def grace_effects(user, size):
    entry, effect, rarity = aliased(Node), aliased(Node), aliased(Node)
    return (_party(size, cast(effect.value, Integer), cast(rarity.value, Integer))
            .join(Node, same_card(Node, Slot)).join(entry, _child(Node, entry))
            .join(effect, _child(entry, effect)).join(rarity, _child(entry, rarity))
            .where(Formation.user_id == user, Node.parent == 0, Node.field == "grace",
                   effect.field == "em_effect_id", effect.kind == "integer",
                   rarity.field == "em_rarity", rarity.kind == "integer"))


def save_settings(db, user, character, auto_sell, auto_awake):
    db.sync(CharacterSettings(user, character, int(auto_sell), int(auto_awake)),
            only=(CharacterSettings.auto_sell, CharacterSettings.auto_awake))
