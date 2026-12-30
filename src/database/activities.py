"""Persistent local event counters, receipts and friend gifts."""

from contextlib import contextmanager

from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.mysql import insert

from . import card_queries, structured_values, tables
from .commander import CommanderTransaction
from .core import _write_transaction
from .friends import Friends
from .tables import (
    ActivityGifts as Gift, ActivityProgress as Metric, BattleNodes as Node, CharacterInstances as Card,
    GachaDraws, LocalOrders as Order, PlayerItems as Item,
)


def _marked(prefix):
    return select(Metric.user_id).where(Metric.user_id == Order.user_id,
                                        Metric.metric == func.concat(prefix, Order.receipt)).exists()


def _closed():
    drawn = select(GachaDraws.id).where(GachaDraws.user_id == Order.user_id,
                                        GachaDraws.request_id == func.concat("bill:", Order.receipt)).exists()
    return _marked("item.applied.") | drawn


def _retry(user, order, cutoff):
    mode, sale, quantity, sub = order
    return (select(Order.receipt, Order.mode, Order.sale, Order.quantity, Order.sub)
            .where(Order.user_id == user, Order.request_key.is_(None), Order.mode == mode, Order.sale == sale,
                   Order.quantity == quantity, Order.sub == sub, Order.created > cutoff,
                   ~_marked("bank.canceled."), ~_closed())
            .order_by(Order.created.desc()).limit(1))


def _bank_order(user, receipt):
    state = case((_marked("bank.canceled."), "canceled"), (_closed(), "closed"), else_="open")
    query = select(Order.receipt, Order.mode, state.label("state")).where(Order.user_id == user)
    if receipt is not None:
        query = query.where(Order.receipt == receipt)
    else:
        query = query.having(state == "open")
    return query.order_by(Order.created, Order.receipt).limit(1)


class Activities(Friends, CommanderTransaction):
    def draw_configs(self):
        from .gacha import read_configs
        return read_configs(self._connection)

    def draw_config(self, kind):
        from .gacha import config
        return config(self._connection, kind)

    def boss_configuration(self):
        from .gacha import boss_configuration
        return boss_configuration(self._connection.reader(shared=True))

    def draw_cost(self, kind):
        from .gacha import draw_cost
        return draw_cost(self._connection, kind)

    def draw_weights(self, kind):
        from .gacha import roster_kind
        rows = self._connection.fetch(
                   tables.DrawMembers, tables.DrawMembers.char_id, tables.DrawMembers.weight,
                   order_by=(tables.DrawMembers.sequence_no,), kind=roster_kind(kind)).fetchall()
        return dict(rows)

    def snapshot(self, user, slot):
        rows = self._connection.fetch(
                   tables.BattleNodes, tables.BattleNodes.node, tables.BattleNodes.parent,
                   tables.BattleNodes.field, tables.BattleNodes.kind, tables.BattleNodes.value,
                   order_by=(tables.BattleNodes.node,), user_id=user, slot=slot).fetchall()
        return structured_values.unflatten(rows) if rows else None

    def expired_survival(self, user, now):
        fields = dict(self._connection.execute(select(Node.field, Node.value).where(
            Node.user_id == user, Node.slot == "survival.battle", Node.parent == 0,
            Node.field.in_(("settled", "expires")))).fetchall())
        if fields and fields["settled"] == "0" and now >= int(fields["expires"]):
            return self.snapshot(user, "survival.battle")
        return None

    def store(self, user, slot, data):
        self._connection.remove(tables.BattleNodes, user_id=user, slot=slot)
        if data is not None:
            self._connection.add_all(
                tables.BattleNodes(user, slot, *row) for row in structured_values.flatten(data))

    def item_count(self, user, item):
        row = self._connection.fetch(Item, Item.num, user_id=user, item_id=item, use_item_id=item).fetchone()
        return row[0] if row else 0

    def rank(self, user, metric):
        score = self.value(user, metric)
        return self._connection.execute(select(func.count() + 1).select_from(Metric).where(
            Metric.metric == metric, Metric.value > score)).fetchone()[0] if score else 0

    def consume(self, user, item, count):
        conn = self._connection
        result = conn.execute(update(Item).where(Item.user_id == user, Item.item_id == item,
                                                Item.num >= count).values(num=Item.num - count))
        if not result.rowcount:
            raise LookupError("missing item")
        result = conn.fetch(Item, Item.use_item_id, user_id=user, item_id=item)
        row = result.fetchone()
        if not row:
            raise LookupError("missing item")
        return row[0]

    def value(self, user, key, default=0):
        row = self._connection.fetch(
                  tables.ActivityProgress, tables.ActivityProgress.value, user_id=user, metric=key).fetchone()
        return row[0] if row else default

    def put(self, user, key, value):
        if type(value) is not int or not 0 <= value < 2**31:
            raise OverflowError("invalid activity value")
        self._connection.sync(tables.ActivityProgress(user, key, value))
        return value

    def add(self, user, key, amount, cap=2**31-1):
        return self.put(user, key, min(cap, self.value(user, key) + amount))

    def receipt(self, user, key, order, cutoff):
        if key is not None:
            return self._connection.fetch(
                       tables.LocalOrders, tables.LocalOrders.receipt, tables.LocalOrders.mode,
                       tables.LocalOrders.sale, tables.LocalOrders.quantity, tables.LocalOrders.sub, user_id=user,
                       request_key=key).fetchone()
        return self._connection.execute(_retry(user, order, cutoff)).fetchone()

    def record(self, user, receipt, key, order, now):
        self._connection.add(tables.LocalOrders(user, receipt, key, *order, now))

    def bank_order(self, user, receipt):
        return self._connection.execute(_bank_order(user, receipt)).fetchone()

    def lookup(self, user, receipt, mode):
        return self._connection.execute(select(Order.sale, Order.quantity, Order.sub).where(
            Order.user_id == user, Order.receipt == receipt, Order.mode == mode, ~_marked("bank.canceled."))).fetchone()

    def grant_item(self, user, kind, name, count, icon):
        conn = self._connection
        held = conn.execute(select(Item.num, Item.use_item_id).where(
            Item.user_id == user, Item.item_id == kind).with_for_update()).fetchone()
        if held and (held[1] != kind or held[0] + count > 2147483647):
            raise LookupError("incompatible item or quantity")
        grant = insert(Item.__table__).values(user_id=user, item_id=kind, num=count, use_item_id=kind,
                                              name=name, txt=name, ctgry_id=1, icon_id=icon)
        if not conn.execute(grant.on_duplicate_key_update(num=Item.num + grant.inserted.num)).rowcount:
            raise LookupError("incompatible item or quantity")

    def party_members(self, user):
        return self._connection.execute(card_queries.members(user)).fetchall()

    def party_grace_effects(self, user):
        return self._connection.execute(card_queries.grace_effects(user)).fetchall()

    def encounter(self, user, char):
        # Keep encounters separate from acquisition serials and first-copy flags.
        self._connection.add(tables.CharacterEncounters(user, char), ignore=True)

    def ownership(self, user):
        return dict(self._connection.execute(select(Card.char_id, func.count()).where(
            Card.user_id == user).group_by(Card.char_id)))

    def send(self, user, target, mode, day, name):
        gift = tables.ActivityGifts(None, user, target, mode, day, name)
        return bool(self._connection.add(gift, ignore=True).rowcount)

    def inbox(self, user, mode):
        return self._connection.execute(select(Gift.uid, Gift.sender_name, Gift.sender == Gift.recipient).where(
            Gift.recipient == user, Gift.mode == mode, Gift.claimed == 0).order_by(Gift.uid)).fetchall()

    def claim(self, user, mode, uid):
        if not self._connection.change(
                   tables.ActivityGifts, dict(claimed=1), recipient=user, mode=mode, uid=uid, claimed=0).rowcount:
            raise LookupError("gift already claimed or missing")


@contextmanager
def transaction(db):
    with _write_transaction(db) as connection:
        yield Activities(connection)
