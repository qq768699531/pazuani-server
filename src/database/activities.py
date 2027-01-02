"""活动计数、订单和好友赠礼的数据访问。"""

from sqlalchemy import func, select, update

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


def _drawn(prefix):
    return select(GachaDraws.id).where(GachaDraws.user_id == Order.user_id,
                                        GachaDraws.request_id == func.concat(prefix, Order.receipt)).exists()


class Activities(Friends, CharacterInventoryTransaction):
    def snapshot(self, user, slot):
        rows = self.connection.fetch(
                   tables.BattleNodes, tables.BattleNodes.node, tables.BattleNodes.parent,
                   tables.BattleNodes.field, tables.BattleNodes.kind, tables.BattleNodes.value,
                   order_by=(tables.BattleNodes.node,), user_id=user, slot=slot).fetchall()
        return structured_values.unflatten(rows) if rows else None

    def snapshot_fields(self, user, slot, fields):
        return dict(self.connection.execute(select(Node.field, Node.value).where(
            Node.user_id == user, Node.slot == slot, Node.parent == 0, Node.field.in_(fields))))

    def store(self, user, slot, data):
        self.connection.remove(tables.BattleNodes, user_id=user, slot=slot)
        if data is not None:
            self.insert_snapshot(user, slot, data)

    def insert_snapshot(self, user, slot, data):
        self.connection.add_all(
            tables.BattleNodes(user, slot, *row) for row in structured_values.flatten(data))

    def count_above(self, metric, score):
        return self.connection.execute(select(func.count()).select_from(Metric).where(
            Metric.metric == metric, Metric.value > score)).fetchone()[0]

    def last_raid_metric(self):
        row = self.connection.execute(select(Metric.metric).where(
            Metric.metric.regexp_match(r"^raid_points[.][0-9]+$"))
            .order_by(func.length(Metric.metric).desc(), Metric.metric.desc()).limit(1)).fetchone()
        return row[0] if row else None

    def decrement_item(self, user, item, count):
        result = self.connection.execute(update(Item).where(
            Item.user_id == user, Item.item_id == item, Item.num >= count).values(num=Item.num - count))
        return result.rowcount

    def value(self, user, key, default=0):
        row = self.connection.fetch(
                  tables.ActivityProgress, tables.ActivityProgress.value, user_id=user, metric=key).fetchone()
        return row[0] if row else default

    def put(self, user, key, value):
        self.connection.sync(Metric(user, key, value))

    def keyed_order(self, user, key):
        return self.connection.fetch(Order, Order.receipt, Order.mode, Order.sale, Order.quantity,
                                     Order.sub, user_id=user, request_key=key).fetchone()

    def unmarked_order(self, user, markers, draw_prefix, *, matching=None, after=None):
        query = select(Order.receipt, Order.mode, Order.sale, Order.quantity, Order.sub).where(
            Order.user_id == user, *(~_marked(prefix) for prefix in markers), ~_drawn(draw_prefix))
        if matching is not None:
            mode, sale, quantity, sub = matching
            query = query.where(Order.request_key.is_(None), Order.mode == mode, Order.sale == sale,
                                Order.quantity == quantity, Order.sub == sub, Order.created > after)
            query = query.order_by(Order.created.desc())
        else:
            query = query.order_by(Order.created, Order.receipt)
        return self.connection.execute(query.limit(1)).fetchone()

    def record(self, user, receipt, key, order, now):
        self.connection.add(tables.LocalOrders(user, receipt, key, *order, now))

    def order_marks(self, user, receipt, markers, draw_prefix):
        query = select(Order.mode, Order.sub, *(_marked(prefix) for prefix in markers), _drawn(draw_prefix))
        return self.connection.execute(query.where(Order.user_id == user, Order.receipt == receipt)).fetchone()

    def order_details(self, user, receipt, mode, marker):
        return self.connection.execute(select(Order.sale, Order.quantity, Order.sub, _marked(marker)).where(
            Order.user_id == user, Order.receipt == receipt, Order.mode == mode)).fetchone()

    def party_members(self, user, size):
        return self.connection.execute(card_queries.members(user, size)).fetchall()

    def party_grace_effects(self, user, size):
        return self.connection.execute(card_queries.grace_effects(user, size)).fetchall()

    def encounter(self, user, char):
        # Keep encounters separate from acquisition serials and first-copy flags.
        self.connection.add(tables.CharacterEncounters(user, char), ignore=True)

    def ownership(self, user):
        return dict(self.connection.execute(select(Card.char_id, func.count()).where(
            Card.user_id == user).group_by(Card.char_id)))

    def send(self, user, target, mode, day, name):
        gift = tables.ActivityGifts(None, user, target, mode, day, name)
        cursor = self.connection.add(gift, ignore=True)
        return cursor.lastrowid if cursor.rowcount else None

    def inbox(self, user, mode):
        return self.connection.execute(select(Gift.uid, Gift.sender_name, Gift.sender).where(
            Gift.recipient == user, Gift.mode == mode, Gift.claimed == 0).order_by(Gift.uid)).fetchall()

    def claim(self, user, mode, uid):
        return self.connection.change(Gift, dict(claimed=1), recipient=user, mode=mode,
                                      uid=uid, claimed=0).rowcount
