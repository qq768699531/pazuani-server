"""Lossless ordered storage of JSON-compatible values in relational rows."""

import math


def flatten(value, columns=()):
    rows = []

    def visit(item, parent, key):
        index = len(rows)
        if parent == 0 and key in columns:
            rows.append((index, parent, key, "column", None))
            return
        if isinstance(item, dict):
            kind, stored = "object", None
        elif isinstance(item, list):
            kind, stored = "array", None
        elif item is None:
            kind, stored = "null", None
        elif type(item) is bool:
            kind, stored = "bool", "1" if item else "0"
        elif type(item) is int:
            kind, stored = "integer", str(item)
        elif type(item) is float and math.isfinite(item):
            kind, stored = "real", item.hex()
        elif isinstance(item, str):
            kind, stored = "text", item
        else:
            raise ValueError("unsupported structured value")
        rows.append((index, parent, key, kind, stored))
        if kind == "object":
            for name, child in item.items():
                if not isinstance(name, str):
                    raise ValueError("structured object keys must be strings")
                visit(child, index, name)
        elif kind == "array":
            for position, child in enumerate(item):
                visit(child, index, str(position))

    visit(value, None, None)
    return rows


def _attach_child(objects, parent, key, item):
    if parent not in objects or not isinstance(key, str):
        raise ValueError("invalid structured parent")
    container = objects[parent]
    if isinstance(container, dict):
        if key in container:
            raise ValueError("duplicate structured field")
        container[key] = item
    elif isinstance(container, list) and key == str(len(container)):
        container.append(item)
    else:
        raise ValueError("invalid structured child")


def unflatten(rows, columns=None):
    columns = {} if columns is None else columns
    objects = {}
    root = None
    for expected, (index, parent, key, kind, value) in enumerate(rows):
        if index != expected or (index == 0 and (parent is not None or key is not None)):
            raise ValueError("invalid structured value ordering")
        if kind == "column" and parent == 0 and key in columns and value is None:
            item = columns[key]
        elif kind == "object" and value is None:
            item = {}
        elif kind == "array" and value is None:
            item = []
        elif kind == "null" and value is None:
            item = None
        elif kind == "bool" and value in ("0", "1"):
            item = value == "1"
        elif kind == "integer" and isinstance(value, str):
            item = int(value)
            if str(item) != value:
                raise ValueError("invalid structured integer")
        elif kind == "real" and isinstance(value, str):
            item = float.fromhex(value)
            if not math.isfinite(item):
                raise ValueError("invalid structured real")
        elif kind == "text" and isinstance(value, str):
            item = value
        else:
            raise ValueError("invalid structured value")
        if index == 0:
            root = item
        else:
            _attach_child(objects, parent, key, item)
        if isinstance(item, (dict, list)):
            objects[index] = item
    if not rows:
        raise ValueError("missing structured value")
    return root
