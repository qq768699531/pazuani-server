"""Persistent local event counters, receipts and friend gifts."""
from contextlib import contextmanager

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
        rows = self._connection.execute(_sql("draw_weights"), (roster_kind(kind),)).fetchall()
        return dict(rows)

    def snapshot(self, user, slot):
        rows = self._connection.execute(_sql("battle_read"), (user, slot)).fetchall()
        return structured_values.unflatten(rows) if rows else None

    def expired_survival(self, user, now):
        fields = dict(self._connection.execute(_sql("survival_expiry"), (user,)).fetchall())
        if fields and fields["settled"] == "0" and now >= int(fields["expires"]):
            return self.snapshot(user, "survival.battle")
        return None

    def store(self, user, slot, data):
        self._connection.execute(_sql("battle_remove"), (user, slot))
        if data is not None:
            self._connection.executemany(_sql("battle_save"),
                                         ((user, slot, *row) for row in structured_values.flatten(data)))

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
        row = self._connection.execute(_sql("activity_value"), (user, key)).fetchone()
        return row[0] if row else default

    def put(self, user, key, value):
        if type(value) is not int or not 0 <= value < 2**31:
            raise OverflowError("invalid activity value")
        self._connection.execute(_sql("activity_put"), (user, key, value))
        return value

    def add(self, user, key, amount, cap=2**31-1):
        return self.put(user, key, min(cap, self.value(user, key) + amount))

    def receipt(self, user, key, order, cutoff):
        if key is not None:
            return self._connection.execute(_sql("activity_order"), (user, key)).fetchone()
        return self._connection.execute(_sql("activity_retry"), (user, *order, cutoff)).fetchone()

    def record(self, user, receipt, key, order, now):
        self._connection.execute(_sql("activity_record"), (user, receipt, key, *order, now))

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
        self._connection.execute(_sql("record_character_encounter"), (user, char))

    def ownership(self, user):
        return dict(self._connection.execute(_sql("activity_ownership"), (user,)))

    def send(self, user, target, mode, day, name):
        return bool(self._connection.execute(_sql("activity_send"), (user, target, mode, day, name)).rowcount)

    def inbox(self, user, mode):
        return self._connection.execute(_sql("activity_inbox"), (user, mode)).fetchall()

    def claim(self, user, mode, uid):
        if not self._connection.execute(_sql("activity_claim"), (user, mode, uid)).rowcount:
            raise LookupError("gift already claimed or missing")


@contextmanager
def transaction(db):
    with _write_transaction(db) as connection:
        yield Activities(connection)
