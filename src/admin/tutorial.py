"""Monotonic tutorial edits without replaying rewards or changing event ledgers."""

from database import core
from game import tutorial as rules
from database.inventory import InventoryTransaction
from database.core import revision

from .records import validate_user_id


def _tutorial(transaction, user_id):
    row = transaction.tutorial_state(user_id)
    if row is None:
        raise LookupError("player not found")
    pending, completed, topics = row
    if (completed and pending is not None) or (not completed and pending is None):
        raise ValueError("tutorial state is inconsistent")
    values = {"progress": rules.TUTORIAL_CLEAR if completed else pending, "topics": topics}
    return {"values": values, "revision": revision(row), "completed": bool(completed)}


def tutorial(path, user_id):
    validate_user_id(user_id)
    with core.transaction(path, InventoryTransaction, write=False) as transaction:
        return _tutorial(transaction, user_id)


def update_tutorial(path, user_id, changes, expected, confirmed_complete=False):
    validate_user_id(user_id)
    if (not isinstance(changes, dict) or not changes or not set(changes) <= {"progress", "topics"}
            or not isinstance(expected, str) or type(confirmed_complete) is not bool):
        raise ValueError("invalid tutorial changes")
    with core.transaction(path, InventoryTransaction) as transaction:
        current = _tutorial(transaction, user_id)
        if current["revision"] != expected:
            raise ValueError("tutorial changed since it was loaded")
        if "topics" in changes:
            topics = changes["topics"]
            if (type(topics) is not int or not 0 <= topics < 2 ** 32
                    or topics | current["values"]["topics"] != topics):
                raise ValueError("tutorial topic bits can only be added")
            rules.add_topics(transaction, user_id, topics)
        if "progress" in changes:
            if (changes["progress"] == rules.TUTORIAL_CLEAR
                    and not current["completed"] and not confirmed_complete):
                raise ValueError("tutorial completion requires explicit confirmation")
            if not rules.advance(transaction, user_id, changes["progress"]):
                raise ValueError("tutorial progress cannot regress")
        return _tutorial(transaction, user_id)
