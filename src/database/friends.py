"""Friend operations sharing a save transaction with capacity checks."""

from sqlalchemy import String, and_, cast, func, select

from . import player_queries as queries
from . import card_queries, tables
from .core import connect
from .inventory import InventoryTransaction


def my_friend_data(db, user):
    """Read both sides of accepted friendships and their settings in one snapshot."""
    with connect(db) as connection:
        return connection.execute(queries.friend_data(user)).fetchall()


def _players():
    user = tables.PlayerSaves.user_id
    home, formation = tables.PlayerHomeSettings, tables.CharacterFormation
    slot, card = tables.CharacterFormationSlots, tables.CharacterInstances
    occupied = (select(slot.user_id).join_from(slot, card, card_queries.same_card(slot, card))
                .where(slot.user_id == user, slot.tbl_id == formation.equip_tbl_id,
                       ~card_queries.stored(card)).exists())
    return (select(user).join(tables.MobageAccounts, cast(tables.MobageAccounts.user_id, String) == user)
            .join(tables.TutorialCompleted, tables.TutorialCompleted.user_id == user)
            .join(tables.CommanderExperience, tables.CommanderExperience.user_id == user)
            .join(home, home.user_id == user).join(formation, formation.user_id == user)
            .where(home.display_name != "", occupied,
                   ~select(tables.AccountDeletions.user_id).where(tables.AccountDeletions.user_id == user).exists(),
                   ~select(tables.BuiltinHelpers.user_id).where(tables.BuiltinHelpers.user_id == user).exists()))


class Friends(InventoryTransaction):
    def wanderers(self, user, linked):
        key, login = tables.PlayerSaves.user_id, tables.ActivityProgress
        query = (_players().outerjoin(login, and_(login.user_id == key, login.metric == "login.last"))
                 .where(key.not_in([user, *linked]))
                 .order_by(func.floor(login.value / 86400).desc(), func.rand()))
        return [r[0] for r in self.connection.reader().execute(query)]

    def available_wanderer(self, other):
        query = _players().where(tables.PlayerSaves.user_id == other)
        return self.connection.reader().execute(query).fetchone() is not None

    def registered_account(self, number):
        """Resolve a previously issued ID without allocating one during battle reads."""
        row = self.connection.fetch(tables.FriendIds, tables.FriendIds.user_id, public_id=number).fetchone()
        return row[0] if row else None

    def builtin_helpers(self):
        helpers = tables.BuiltinHelpers
        return [row[0] for row in self.connection.execute(select(helpers.user_id).join(
            tables.PlayerSaves, tables.PlayerSaves.user_id == helpers.user_id).order_by(helpers.user_id))]

    def friends(self, user):
        f = queries.friendships(user).c
        return dict(self.connection.execute(select(f.other_id, f.since).order_by(f.since, f.other_id)))

    def incoming(self, user):
        return [r[0] for r in self.connection.fetch(
                        tables.PendingFriendRequests, tables.PendingFriendRequests.sender_id,
                        order_by=(tables.PendingFriendRequests.sender_id,), recipient_id=user)]

    def outgoing(self, user):
        return [r[0] for r in self.connection.fetch(
                        tables.PendingFriendRequests, tables.PendingFriendRequests.recipient_id,
                        order_by=(tables.PendingFriendRequests.recipient_id,), sender_id=user)]

    def cancel(self, sender, recipient):
        return self.connection.remove(tables.PendingFriendRequests, sender_id=sender, recipient_id=recipient).rowcount

    def stored_number(self, user, *, lock=False):
        ids = tables.FriendIds
        if lock:
            return self.connection.execute(select(ids.public_id).where(ids.user_id == user).with_for_update()).fetchone()
        return self.connection.reader().fetch(ids, ids.public_id, user_id=user).fetchone()

    def reserve_number(self, user, number):
        return self.connection.add(tables.FriendIds(user, number), ignore=True).rowcount

    def request(self, sender, recipient):
        self.connection.execute(queries.request(recipient, sender))

    def remove_pair(self, first, second):
        self.connection.remove(tables.Friendships, first_id=first, second_id=second)

    def insert_pair(self, first, second, now):
        self.connection.add(tables.Friendships(first, second, now))
