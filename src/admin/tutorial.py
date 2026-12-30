"""Monotonic tutorial edits without replaying rewards or changing event ledgers."""

from database import core, inventory
from database.core import revision
from .records import SQL, validate_user_id


def _tutorial(db, user_id):
    row = inventory.InventoryTransaction(db).tutorial_state(user_id)
    if row is None:
        raise LookupError("player not found")
    pending, completed, topics = row
    if (completed and pending is not None) or (not completed and pending is None):
        raise ValueError("tutorial state is inconsistent")
    values = {"progress": core.TUTORIAL_CLEAR if completed else pending, "topics": topics}
    return {"values": values, "revision": revision(row), "completed": bool(completed)}


def tutorial(path, user_id):
    validate_user_id(user_id)
    with core.connect(path) as db:
        db.execute(SQL["begin_read"])
        return _tutorial(db, user_id)


def update_tutorial(path, user_id, changes, expected, confirmed_complete=False):
    validate_user_id(user_id)
    if (not isinstance(changes, dict) or not changes or not set(changes) <= {"progress", "topics"}
            or not isinstance(expected, str) or type(confirmed_complete) is not bool):
        raise ValueError("invalid tutorial changes")
    with core.connect(path) as db, db:
        db.execute(SQL["begin_write"])
        current = _tutorial(db, user_id)
        if current["revision"] != expected:
            raise ValueError("tutorial changed since it was loaded")
        transaction = inventory.InventoryTransaction(db)
        if "topics" in changes:
            topics = changes["topics"]
            if (type(topics) is not int or not 0 <= topics < 2 ** 32
                    or topics | current["values"]["topics"] != topics):
                raise ValueError("tutorial topic bits can only be added")
            transaction.add_tutorial_topics(user_id, topics)
        if "progress" in changes:
            if (changes["progress"] == core.TUTORIAL_CLEAR
                    and not current["completed"] and not confirmed_complete):
                raise ValueError("tutorial completion requires explicit confirmation")
            if not transaction.advance_tutorial_progress(user_id, changes["progress"]):
                raise ValueError("tutorial progress cannot regress")
        return _tutorial(db, user_id)
