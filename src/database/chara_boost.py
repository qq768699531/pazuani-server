"""Global character boost schedule shared by the signed API and admin editor."""

from sqlalchemy import delete, select, tuple_, update

from . import core
from . import tables
from .core import connect


class RevisionConflict(Exception):
    pass


def _revision(connection):
    row = connection.get(tables.CharaBoostRevision, id=1)
    if row is None:
        raise LookupError("character boost schedule not initialized")
    return str(row.revision)


def _rows(connection, now=None):
    boost = tables.CharaBoost
    query = select(boost).order_by(boost.chara_id, boost.start_date)
    if now is not None:
        query = query.where(boost.start_date <= now, boost.end_date > now)
    return list(boost.rows(connection.execute(query)))


def read(db):
    with connect(db) as connection:
        revision = _revision(connection)
        return _rows(connection), revision


def active(db, now):
    with connect(db) as connection:
        return _rows(connection, now)


def save(db, rows, expected):
    """Replace the validated schedule under one revision lock, including empty saves."""
    values = [tables.CharaBoost(id=None, **row) for row in rows]
    values.sort(key=lambda row: (row.chara_id, row.start_date))
    with core.transaction(db) as connection:
        # The MySQL adapter locks this singleton FOR UPDATE.
        if _revision(connection) != expected:
            raise RevisionConflict("character boost schedule changed")
        # Keep Directus record IDs for unchanged business keys.
        boost = tables.CharaBoost
        existing = set(connection.fetch(boost, boost.chara_id, boost.start_date))
        removed = existing - {(row.chara_id, row.start_date) for row in values}
        if removed:
            connection.execute(delete(boost).where(tuple_(boost.chara_id, boost.start_date).in_(sorted(removed))))
        connection.sync(*values)
        revision = tables.CharaBoostRevision
        connection.execute(update(revision).where(revision.id == 1).values(revision=revision.revision + 1))
        return _rows(connection), _revision(connection)
