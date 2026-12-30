"""Global character boost schedule shared by the signed API and admin editor."""

from sqlalchemy import delete, select, tuple_, update

from . import tables
from .core import _write_transaction, connect


class RevisionConflict(Exception):
    pass


STAGES = ("normal_stage", "bigboss_stage", "survival_stage", "tough_enemy_stage")


def initialize(db):
    with _write_transaction(db) as connection:
        connection.add(tables.CharaBoostRevision(1, 0), ignore=True)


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
    result = []
    for row in boost.rows(connection.execute(query)):
        flags = {stage: getattr(row, stage) for stage in STAGES}
        if any(flag not in (0, 1) for flag in flags.values()):
            raise ValueError("invalid character boost stage")
        result.append(dict(chara_id=row.chara_id, start_date=row.start_date, end_date=row.end_date,
                           atk_rate=row.atk_rate, **{key: bool(value) for key, value in flags.items()}))
    return result


def read(db):
    with connect(db) as connection:
        revision = _revision(connection)
        return _rows(connection), revision


def active(db, now):
    with connect(db) as connection:
        return _rows(connection, now)


def save(db, rows, expected):
    """Replace the validated schedule under one revision lock, including empty saves."""
    values = []
    last_end = {}
    for row in sorted(rows, key=lambda item: (item["chara_id"], item["start_date"])):
        chara_id, start, end = row["chara_id"], row["start_date"], row["end_date"]
        if chara_id in last_end and start < last_end[chara_id]:
            raise ValueError("overlapping character boosts")
        last_end[chara_id] = end
        values.append(tables.CharaBoost(None, chara_id, start, end, row["atk_rate"], *(int(row[k]) for k in STAGES)))
    with _write_transaction(db) as connection:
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
