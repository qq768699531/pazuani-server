"""Read friendships and pending requests for the player browser."""

from database import activities
from database.core import revision
from game import friends, numeric_rules
from .records import validate_user_id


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
    with activities.transaction(db) as tx:
        return _state(tx, validate_user_id(user_id), rules)
