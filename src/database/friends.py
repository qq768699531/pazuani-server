"""Friend operations sharing a save transaction with capacity checks."""

import secrets
from contextlib import contextmanager

from sqlalchemy import select

from . import player_queries as queries
from . import tables
from .core import _write_transaction, connect
from .inventory import InventoryTransaction


def _helper_number():
    # Eight digits keep non-player aliases outside the entire SDK sequence.
    return 10_000_000 + secrets.randbelow(90_000_000)


def my_friend_data(db, user):
    """Read both sides of accepted friendships and their settings in one snapshot."""
    with connect(db) as connection:
        return connection.execute(queries.friend_data(user)).fetchall()


class Friends(InventoryTransaction):
    def public_id(self, user):
        row = self._connection.reader().fetch(tables.FriendIds, tables.FriendIds.public_id, user_id=user).fetchone()
        if row:
            return row[0]
        if not self.save_exists(user):
            raise LookupError("missing player")
        # Player numbers are authoritative across SDK, search, battles and ranking.
        candidate = int(user) if user.isascii() and user.isdecimal() and len(user) <= 10 else 0
        numeric = 0 < candidate < 2**31 and str(candidate) == user
        while True:
            if not numeric:
                candidate = _helper_number()
                if self.save_exists(str(candidate)):
                    continue
            if self._connection.add(tables.FriendIds(user, candidate), ignore=True).rowcount:
                return candidate
            # The initial snapshot can predate another registration of this
            # player. Read the winning row only after the unique key conflict.
            current = self._connection.execute(select(tables.FriendIds.public_id).where(
                tables.FriendIds.user_id == user).with_for_update()).fetchone()
            if current and (not numeric or current[0] == candidate):
                return current[0]
            if numeric:
                raise LookupError("player number already assigned")

    def registered_account(self, number):
        """Resolve a previously issued ID without allocating one during battle reads."""
        row = self._connection.fetch(tables.FriendIds, tables.FriendIds.user_id, public_id=number).fetchone()
        return row[0] if row else None

    def account(self, number):
        # Don't take a gap lock on the unique index before inserting a new
        # mapping. Revalidate existing aliases with a current read.
        reader = Friends(self._connection.reader())
        if reader.registered_account(number) is not None:
            return self.registered_account(number)
        user = str(number)
        if self.save_exists(user) and self.public_id(user) == number:
            return user
        return None

    def builtin_helpers(self):
        helpers = tables.BuiltinHelpers
        return [row[0] for row in self._connection.execute(select(helpers.user_id).join(
            tables.PlayerSaves, tables.PlayerSaves.user_id == helpers.user_id).order_by(helpers.user_id))]

    def friends(self, user):
        f = queries.friendships(user).c
        return dict(self._connection.execute(select(f.other_id, f.since).order_by(f.since, f.other_id)))

    def incoming(self, user):
        return [r[0] for r in self._connection.fetch(
                        tables.PendingFriendRequests, tables.PendingFriendRequests.sender_id,
                        order_by=(tables.PendingFriendRequests.sender_id,), recipient_id=user)]

    def outgoing(self, user):
        return [r[0] for r in self._connection.fetch(
                        tables.PendingFriendRequests, tables.PendingFriendRequests.recipient_id,
                        order_by=(tables.PendingFriendRequests.recipient_id,), sender_id=user)]

    def cancel(self, sender, recipient):
        return self._connection.remove(tables.PendingFriendRequests, sender_id=sender, recipient_id=recipient).rowcount

    def change(self, user, other, action, now):
        pair = sorted((user, other))
        if action == "friend_pending_delete":
            self.cancel(user, other)
        elif action == "delete_friend":
            self._connection.remove(tables.Friendships, first_id=pair[0], second_id=pair[1])
            self.cancel(other, user)
        elif other in self.friends(user):
            return True
        elif action == "request_friend":
            if other in self.incoming(user):
                return False
            self._connection.execute(queries.request(other, user))
        elif action == "approval_friend":
            if not self.cancel(other, user):
                return False
            self.cancel(user, other)
            # Allocate both public IDs in the same transaction as acceptance.
            for member in pair:
                self.public_id(member)
            self._connection.add(tables.Friendships(*pair, now))
        else:
            raise ValueError("unknown friendship operation")
        return True


@contextmanager
def transaction(db):
    with _write_transaction(db) as connection:
        yield Friends(connection)
