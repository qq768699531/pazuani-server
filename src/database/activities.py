"""Persistent local event counters, receipts and friend gifts."""
from contextlib import contextmanager

from . import tables
from .commander import CommanderTransaction
from .core import _sql, _write_transaction
from .friends import Friends
from . import structured_values


class Activities(Friends, CommanderTransaction):
    def draw_configs(self):
        from .gacha import read_configs
        return read_configs(self._connection)

    def draw_config(self, kind):
        from .gacha import config
        return config(self._connection, kind)

    def boss_configuration(self):
        from .core import shared_reader
        from .gacha import boss_configuration
        return boss_configuration(shared_reader(self._connection))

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
        fields = dict(self._connection.execute(_sql("survival_expiry"), (user,)).fetchall())
        if fields and fields["settled"] == "0" and now >= int(fields["expires"]):
            return self.snapshot(user, "survival.battle")
        return None

    def store(self, user, slot, data):
        self._connection.remove(tables.BattleNodes, user_id=user, slot=slot)
        if data is not None:
            self._connection.add_all(
                tables.BattleNodes(user, slot, *row) for row in structured_values.flatten(data))

    def item_count(self, user, item):
        row = self._connection.execute(_sql("activity_item_count"), (user, item)).fetchone()
        return row[0] if row else 0

    def rank(self, user, metric):
        score = self.value(user, metric)
        return self._connection.execute(_sql("activity_rank"), (metric, score)).fetchone()[0] if score else 0

    def consume(self, user, item, count):
        conn = self._connection
        result = conn.execute(_sql("consume_recovery_item"), (count, user, item))
        if not result.rowcount:
            raise LookupError("missing item")
        result = conn.execute(conn.statements["consumed_item_type"], (user, item))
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
        return self._connection.execute(_sql("activity_retry"), (user, *order, cutoff)).fetchone()

    def record(self, user, receipt, key, order, now):
        self._connection.add(tables.LocalOrders(user, receipt, key, *order, now))

    def bank_order(self, user, receipt):
        return self._connection.execute(_sql("bank_order"), (user, receipt)).fetchone()

    def lookup(self, user, receipt, mode):
        return self._connection.execute(_sql("activity_lookup"), (user, receipt, mode)).fetchone()

    def grant_item(self, user, kind, name, count, icon):
        conn = self._connection
        held = conn.execute(conn.statements["grant_balance"], (user, kind)).fetchone()
        if held and (held[1] != kind or held[0] + count > 2147483647):
            raise LookupError("incompatible item or quantity")
        args = (user, kind, count, kind, name, name, icon)
        if not conn.execute(_sql("activity_grant"), args).rowcount:
            raise LookupError("incompatible item or quantity")

    def party_members(self, user):
        return self._connection.execute(_sql("activity_party_members"), (user,)).fetchall()

    def party_grace_effects(self, user):
        return self._connection.execute(_sql("activity_party_grace_effects"), (user,)).fetchall()

    def encounter(self, user, char):
        # Keep encounters separate from acquisition serials and first-copy flags.
        self._connection.add(tables.CharacterEncounters(user, char), ignore=True)

    def ownership(self, user):
        return dict(self._connection.execute(_sql("activity_ownership"), (user,)))

    def send(self, user, target, mode, day, name):
        gift = tables.ActivityGifts(None, user, target, mode, day, name)
        return bool(self._connection.add(gift, ignore=True).rowcount)

    def inbox(self, user, mode):
        return self._connection.execute(_sql("activity_inbox"), (user, mode)).fetchall()

    def claim(self, user, mode, uid):
        if not self._connection.change(
                   tables.ActivityGifts, dict(claimed=1), recipient=user, mode=mode, uid=uid, claimed=0).rowcount:
            raise LookupError("gift already claimed or missing")


@contextmanager
def transaction(db):
    with _write_transaction(db) as connection:
        yield Activities(connection)
