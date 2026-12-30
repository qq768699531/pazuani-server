"""Versioned story configuration in MySQL."""
import json

from . import core, tables

_CONFLICT = "剧情已被其他操作更新，请重新打开页面后编辑"


def _read(conn):
    row = conn.get(tables.StoryEdits, id=1)
    return json.loads(row.payload)


def edits(db):
    with core.connect(db) as conn:
        return _read(conn)


def snapshot(db):
    with core.connect(db) as conn:
        rows = {row.part_id: json.loads(row.payload)
                for row in conn.find(tables.StorySchedule, order_by=(tables.StorySchedule.position,))}
        actors = {row.id: json.loads(row.payload)
                  for row in conn.find(tables.StoryActors)}
        return rows, actors, _read(conn)


def save(db, changes, expected):
    if type(expected) is not int or expected != changes["revision"]:
        raise ValueError(_CONFLICT)
    payload = json.dumps(dict(changes, revision=expected + 1), ensure_ascii=False)
    with core._write_transaction(db) as conn:
        changed = conn.change(tables.StoryEdits, dict(revision=expected + 1, payload=payload),
                              id=1, revision=expected)
        if changed.rowcount != 1:
            raise ValueError(_CONFLICT)
