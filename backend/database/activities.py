"""Persistent local event counters, receipts and friend gifts."""
from contextlib import contextmanager

from .commander import CommanderTransaction
from .core import _sql, _write_transaction
from .friends import Friends


class Activities(Friends, CommanderTransaction):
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

    def lookup(self, user, receipt, mode):
        return self._connection.execute(_sql("activity_lookup"), (user, receipt, mode)).fetchone()

    def grant_item(self, user, kind, name, count, icon):
        if not self._connection.execute(_sql("activity_grant"),
                                        (user, kind, count, kind, name, name, icon)).rowcount:
            raise LookupError("incompatible item or quantity")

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
