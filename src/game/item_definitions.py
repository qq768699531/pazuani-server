"""Provisional item metadata overrides. Inventory quantities and use types stay intact."""

from database import core
from database import tables
from database.core import connect, revision


_FIELDS = ("use_item_id", "name", "txt", "ctgry_id", "icon_id")


def _record(row):
    values = dict(zip(_FIELDS, row[1:]))
    return {"item_id": row[0], "values": values, "revision": revision(row)}


def catalog(db):
    with connect(db) as connection:
        return {"items": [_record(row) for row in connection.fetch(
                        tables.ItemMaster, order_by=(tables.ItemMaster.item_id,))]}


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
    # 原生表单回传加载时的字段，和列表返回的版本号使用相同的比较条件。
    if isinstance(expected, dict) and set(expected) == set(_FIELDS):
        expected = revision((item_id, *(expected[key] for key in _FIELDS)))
    with core.transaction(db) as connection:
        current = connection.fetch(tables.ItemMaster, item_id=item_id).fetchone()
        if current is None:
            raise LookupError("item not found")
        if expected != revision(current):
            raise ValueError("道具已变更，请重新读取")
        if current[1] != values["use_item_id"]:
            raise ValueError(f"道具 {item_id} 的使用类型固定，不能修改")
        row = (item_id, *(values[key] for key in _FIELDS))
        connection.change(tables.ItemMaster, {k: values[k] for k in _FIELDS[1:]}, item_id=item_id)
        return _record(row)
