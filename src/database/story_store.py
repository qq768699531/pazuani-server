"""Versioned story configuration in MySQL."""
import json

from . import core

_CONFLICT = "剧情已被其他操作更新，请重新打开页面后编辑"


def _read(conn):
    return json.loads(conn.execute("SELECT payload FROM story_edits WHERE id=1").fetchone()[0])


def edits(db):
    with core.connect(db) as conn:
        return _read(conn)


def snapshot(db):
    with core.connect(db) as conn:
        rows = {key: json.loads(payload) for key, payload in
                conn.execute("SELECT part_id,payload FROM story_schedule ORDER BY position")}
        actors = {key: json.loads(payload) for key, payload in
                  conn.execute("SELECT id,payload FROM story_actors")}
        return rows, actors, _read(conn)


def save(db, changes, expected):
    if type(expected) is not int or expected != changes["revision"]:
        raise ValueError(_CONFLICT)
    payload = json.dumps(dict(changes, revision=expected + 1), ensure_ascii=False)
    with core._write_transaction(db) as conn:
        changed = conn.execute("UPDATE story_edits SET revision=?,payload=? WHERE id=1 AND revision=?",
                               (expected + 1, payload, expected))
        if changed.rowcount != 1:
            raise ValueError(_CONFLICT)
