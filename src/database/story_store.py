"""Versioned story configuration in MySQL."""
import json

from . import core, tables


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


def update_edits(conn, changes, expected):
    payload = json.dumps(changes, ensure_ascii=False)
    return conn.change(tables.StoryEdits, dict(revision=changes["revision"], payload=payload),
                       id=1, revision=expected).rowcount
