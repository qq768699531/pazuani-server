"""Global character boost schedule shared by the signed API and admin editor."""

from .core import _sql, _write_transaction, connect


class RevisionConflict(Exception):
    pass


STAGES = ("normal_stage", "bigboss_stage", "survival_stage", "tough_enemy_stage")


def initialize(db):
    with _write_transaction(db) as connection:
        connection.execute(_sql("seed_chara_boost_revision"))


def _revision(connection):
    row = connection.execute(_sql("chara_boost_revision")).fetchone()
    if row is None:
        raise LookupError("character boost schedule not initialized")
    return str(row[0])


def _rows(cursor):
    result = []
    for chara_id, start, end, rate, *flags in cursor:
        if any(flag not in (0, 1) for flag in flags):
            raise ValueError("invalid character boost stage")
        result.append(dict(chara_id=chara_id, start_date=start, end_date=end, atk_rate=rate,
                           **dict(zip(STAGES, map(bool, flags), strict=True))))
    return result


def read(db):
    with connect(db) as connection:
        connection.execute(_sql("inventory_transaction_01"))
        revision = _revision(connection)
        return _rows(connection.execute(_sql("chara_boost_all"))), revision


def active(db, now):
    with connect(db) as connection:
        return _rows(connection.execute(_sql("chara_boost_active"), (now, now)))


def save(db, rows, expected):
    """Replace the validated schedule under one revision lock, including empty saves."""
    values = []
    last_end = {}
    for row in sorted(rows, key=lambda item: (item["chara_id"], item["start_date"])):
        chara_id, start, end = row["chara_id"], row["start_date"], row["end_date"]
        if chara_id in last_end and start < last_end[chara_id]:
            raise ValueError("overlapping character boosts")
        last_end[chara_id] = end
        values.append((chara_id, start, end, row["atk_rate"], *(int(row[k]) for k in STAGES)))
    with _write_transaction(db) as connection:
        # The MySQL adapter locks this singleton FOR UPDATE.
        if _revision(connection) != expected:
            raise RevisionConflict("character boost schedule changed")
        # Keep Directus record IDs for unchanged business keys.
        removed = set(connection.execute(_sql("chara_boost_keys"))) - {v[:2] for v in values}
        if removed:
            connection.executemany(_sql("chara_boost_remove"), sorted(removed))
        if values:
            connection.executemany(_sql("chara_boost_insert"), values)
        connection.execute(_sql("chara_boost_advance"))
        return _rows(connection.execute(_sql("chara_boost_all"))), _revision(connection)
