"""Read friendships and pending requests for the player browser."""

import database.activities
from game import friends
from game import numeric_rules
from database.admin_definitions import _user_id
from database.admin_player import revision


def _state(tx, user, rules):
    if not tx.save_exists(user):
        raise LookupError("player not found")
    linked = tx.friends(user)
    data = {"user_id": user, "capacity": friends.limits(tx, user, rules)[2],
            "friends": [{"user_id": other, "since": since} for other, since in linked.items()],
            "incoming": tx.incoming(user), "outgoing": tx.outgoing(user)}
    return {**data, "revision": revision(data)}


def detail(db, user_id):
    rules = numeric_rules.load_commander_progression(db)
    with database.activities.transaction(db) as tx:
        return _state(tx, _user_id(user_id), rules)
