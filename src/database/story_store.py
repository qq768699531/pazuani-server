"""Versioned story configuration in MySQL and isolated file fixtures."""
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from . import core

_file_lock = Lock()
_CONFLICT = "剧情已被其他操作更新，请重新打开页面后编辑"


def _read(conn):
    return json.loads(conn.execute("SELECT payload FROM story_edits WHERE id=1").fetchone()[0])


def edits(db):
    if getattr(db, "mysql", None):
        with core.connect(db) as conn:
            return _read(conn)
    definitions = getattr(db, "definitions", None)
    if definitions:
        try:
            return json.loads(Path(definitions).with_name("story_edits.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            pass
    return dict(revision=0, parts={}, actors={}, scripts={})


def snapshot(db, schedule):
    if getattr(db, "mysql", None):
        with core.connect(db) as conn:
            rows = {key: json.loads(payload) for key, payload in
                    conn.execute("SELECT part_id,payload FROM story_schedule ORDER BY position")}
            actors = {key: json.loads(payload) for key, payload in
                      conn.execute("SELECT id,payload FROM story_actors")}
            return rows, actors, _read(conn)
    definitions = getattr(db, "definitions", None)
    rows, actors = schedule(Path(definitions).with_name("story_v63000.json")) if definitions else ({}, {})
    return rows, actors, edits(db)


def save(db, changes, expected):
    if type(expected) is not int or expected != changes["revision"]:
        raise ValueError(_CONFLICT)
    payload = json.dumps(dict(changes, revision=expected + 1), ensure_ascii=False)
    if getattr(db, "mysql", None):
        with core._write_transaction(db) as conn:
            changed = conn.execute("UPDATE story_edits SET revision=?,payload=? WHERE id=1 AND revision=?",
                                   (expected + 1, payload, expected))
            if changed.rowcount != 1:
                raise ValueError(_CONFLICT)
        return
    path = Path(db.definitions).with_name("story_edits.json")
    with _file_lock:
        if edits(db)["revision"] != expected:
            raise ValueError(_CONFLICT)
        stream = NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False)
        temp = Path(stream.name)
        try:
            with stream:
                stream.write(payload)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
