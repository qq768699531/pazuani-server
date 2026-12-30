"""Persistent local event counters, receipts and friend gifts."""


from sqlalchemy import case, func, select, update

from . import card_queries, structured_values, tables
from .character import CharacterInventoryTransaction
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


class Activities(Friends, CharacterInventoryTransaction):
    def snapshot(self, user, slot):
        rows = self.connection.fetch(
                   tables.BattleNodes, tables.BattleNodes.node, tables.BattleNodes.parent,
                   tables.BattleNodes.field, tables.BattleNodes.kind, tables.BattleNodes.value,
                   order_by=(tables.BattleNodes.node,), user_id=user, slot=slot).fetchall()
        return structured_values.unflatten(rows) if rows else None

    def expired_survival(self, user, now):
        fields = dict(self.connection.execute(select(Node.field, Node.value).where(
            Node.user_id == user, Node.slot == "survival.battle", Node.parent == 0,
            Node.field.in_(("settled", "expires")))).fetchall())
        if fields and fields["settled"] == "0" and now >= int(fields["expires"]):
            return self.snapshot(user, "survival.battle")
        return None

    def store(self, user, slot, data):
        self.connection.remove(tables.BattleNodes, user_id=user, slot=slot)
        if data is not None:
            self.connection.add_all(
                tables.BattleNodes(user, slot, *row) for row in structured_values.flatten(data))

    def item_count(self, user, item):
        row = self.connection.fetch(Item, Item.num, user_id=user, item_id=item, use_item_id=item).fetchone()
        return row[0] if row else 0

    def rank(self, user, metric):
        score = self.value(user, metric)
        return self.connection.execute(select(func.count() + 1).select_from(Metric).where(
            Metric.metric == metric, Metric.value > score)).fetchone()[0] if score else 0

    def consume(self, user, item, count):
        conn = self.connection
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
        row = self.connection.fetch(
                  tables.ActivityProgress, tables.ActivityProgress.value, user_id=user, metric=key).fetchone()
        return row[0] if row else default

    def put(self, user, key, value):
        if type(value) is not int or not 0 <= value < 2**31:
            raise OverflowError("invalid activity value")
        self.connection.sync(tables.ActivityProgress(user, key, value))
        return value

    def add(self, user, key, amount, cap=2**31-1):
        return self.put(user, key, min(cap, self.value(user, key) + amount))

    def receipt(self, user, key, order, cutoff):
        if key is not None:
            return self.connection.fetch(
                       tables.LocalOrders, tables.LocalOrders.receipt, tables.LocalOrders.mode,
                       tables.LocalOrders.sale, tables.LocalOrders.quantity, tables.LocalOrders.sub, user_id=user,
                       request_key=key).fetchone()
        return self.connection.execute(_retry(user, order, cutoff)).fetchone()

    def record(self, user, receipt, key, order, now):
        self.connection.add(tables.LocalOrders(user, receipt, key, *order, now))

    def bank_order(self, user, receipt):
        return self.connection.execute(_bank_order(user, receipt)).fetchone()

    def lookup(self, user, receipt, mode):
        return self.connection.execute(select(Order.sale, Order.quantity, Order.sub).where(
            Order.user_id == user, Order.receipt == receipt, Order.mode == mode, ~_marked("bank.canceled."))).fetchone()

    def party_members(self, user):
        return self.connection.execute(card_queries.members(user)).fetchall()

    def party_grace_effects(self, user):
        return self.connection.execute(card_queries.grace_effects(user)).fetchall()

    def encounter(self, user, char):
        # Keep encounters separate from acquisition serials and first-copy flags.
        self.connection.add(tables.CharacterEncounters(user, char), ignore=True)

    def ownership(self, user):
        return dict(self.connection.execute(select(Card.char_id, func.count()).where(
            Card.user_id == user).group_by(Card.char_id)))

    def send(self, user, target, mode, day, name):
        gift = tables.ActivityGifts(None, user, target, mode, day, name)
        return bool(self.connection.add(gift, ignore=True).rowcount)

    def inbox(self, user, mode):
        return self.connection.execute(select(Gift.uid, Gift.sender_name, Gift.sender == Gift.recipient).where(
            Gift.recipient == user, Gift.mode == mode, Gift.claimed == 0).order_by(Gift.uid)).fetchall()

    def claim(self, user, mode, uid):
        if not self.connection.change(
                   tables.ActivityGifts, dict(claimed=1), recipient=user, mode=mode, uid=uid, claimed=0).rowcount:
            raise LookupError("gift already claimed or missing")
