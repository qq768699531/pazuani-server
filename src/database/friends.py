"""Friend operations sharing a save transaction with capacity checks."""

from contextlib import contextmanager
import secrets

from .core import _sql, _write_transaction, connect
from .inventory import InventoryTransaction


def _helper_number():
    # Eight digits keep non-player aliases outside the entire SDK sequence.
    return 10_000_000 + secrets.randbelow(90_000_000)


def my_friend_data(db, user):
    """Read both sides of accepted friendships and their settings in one snapshot."""
    with connect(db) as connection:
        return connection.execute(_sql("my_friend_data"), (user,)).fetchall()


class Friends(InventoryTransaction):
    def public_id(self, user):
        row = self._connection.execute(_sql("friend_public_id"), (user,)).fetchone()
        if row:
            return row[0]
        if not self.save_exists(user):
            raise LookupError("missing player")
        # Player numbers are authoritative across SDK, search, battles and ranking.
        candidate = int(user) if user.isascii() and user.isdecimal() and len(user) <= 10 else 0
        if 0 < candidate < 2**31 and str(candidate) == user:
            if self._connection.execute(_sql("friend_assign"), (user, candidate)).rowcount:
                return candidate
            raise LookupError("player number already assigned")
        while True:
            candidate = _helper_number()
            if not self.save_exists(str(candidate)):
                if self._connection.execute(_sql("friend_assign"), (user, candidate)).rowcount:
                    return candidate

    def registered_account(self, number):
        """Resolve a previously issued ID without allocating one during battle reads."""
        row = self._connection.execute(_sql("friend_account"), (number,)).fetchone()
        return row[0] if row else None

    def account(self, number):
        existing = self.registered_account(number)
        if existing is not None:
            return existing
        user = str(number)
        if self.save_exists(user) and self.public_id(user) == number:
            return user
        return None

    def builtin_helpers(self):
        return [row[0] for row in self._connection.execute(_sql("builtin_helpers"))]

    def friends(self, user):
        return dict(self._connection.execute(_sql("friend_list"), (user,)))

    def incoming(self, user):
        return [r[0] for r in self._connection.execute(_sql("friend_incoming"), (user,))]

    def outgoing(self, user):
        return [r[0] for r in self._connection.execute(_sql("friend_outgoing"), (user,))]

    def cancel(self, sender, recipient):
        return self._connection.execute(_sql("friend_cancel"), (sender, recipient)).rowcount

    def change(self, user, other, action, now):
        pair = sorted((user, other))
        if action == "friend_pending_delete":
            self.cancel(user, other)
        elif action == "delete_friend":
            self._connection.execute(_sql("friend_remove"), pair)
            self.cancel(other, user)
        elif other in self.friends(user):
            return True
        elif action == "request_friend":
            if other in self.incoming(user):
                return False
            self._connection.execute(_sql("add_pending_friend_request"), (other, user))
        elif action == "approval_friend":
            if not self.cancel(other, user):
                return False
            self.cancel(user, other)
            # Allocate both public IDs in the same transaction as acceptance.
            for member in pair:
                self.public_id(member)
            self._connection.execute(_sql("friend_accept"), (*pair, now))
        else:
            raise ValueError("unknown friendship operation")
        return True


@contextmanager
def transaction(db):
    with _write_transaction(db) as connection:
        yield Friends(connection)
