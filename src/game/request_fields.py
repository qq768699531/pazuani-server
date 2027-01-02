"""Shared v63000 request field checks."""


def number(data, key, default=None):
    value = data.get(key, default)
    if type(value) is not int or not 0 <= value < 2**31:
        raise ValueError("invalid " + key)
    return value


def array(data, key):
    rows = data.get(key)
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("invalid array")
    return rows
