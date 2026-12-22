"""Provisional item metadata overrides. Inventory quantities and use types stay intact."""

from .admin_player import revision
from .core import _sql, _write_transaction, connect, snapshot_reader


_FIELDS = ("use_item_id", "name", "txt", "ctgry_id", "icon_id")


def _record(row):
    values = dict(zip(_FIELDS, row[1:]))
    return {"item_id": row[0], "values": values, "revision": revision(row)}


def catalog(db):
    with connect(db) as connection:
        return {"items": [_record(row) for row in connection.execute(_sql("list_item_master"))]}


def _number(value):
    if type(value) is not int or not 0 <= value < 2**31:
        raise ValueError("invalid item number")


def save(db, item_id, values, expected):
    _number(item_id)
    if not isinstance(values, dict) or set(values) != set(_FIELDS):
        raise ValueError("invalid item fields")
    for key in ("use_item_id", "ctgry_id", "icon_id"):
        _number(values[key])
    for key, limit in (("name", 128), ("txt", 2048)):
        value = values[key]
        if (not isinstance(value, str) or len(value) > limit or "\0" in value
                or (key == "name" and not value.strip())):
            raise ValueError(f"invalid item {key}")
        value.encode("utf-8")
    with _write_transaction(db) as connection:
        current = connection.execute(_sql("get_item_master"), (item_id,)).fetchone()
        if current is None:
            raise LookupError("item not found")
        if expected != revision(current):
            raise ValueError("道具已变更，请重新读取")
        # Gift grants hold a shared lock on item_master through commit. Take the
        # inventory snapshot after locking the definition, without locking all players.
        if current[1] != values["use_item_id"]:
            conflict = snapshot_reader(connection).execute(
                _sql("conflicting_item_type"), (item_id, values["use_item_id"])).fetchone()
            if conflict:
                raise ValueError(f"道具 {item_id} 的使用类型与玩家库存冲突，无法保存")
        row = (item_id, *(values[key] for key in _FIELDS))
        connection.execute(_sql("update_item_master"), (*row[1:], item_id))
        return _record(row)
