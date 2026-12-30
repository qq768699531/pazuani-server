"""导入用的定义写入操作。"""

import json
import math

from database.definitions import _LIBRARIES, _RULE_TABLES


def insert_skill_with_effect(db, row, effect):
    kind = row.get("kind", "skill")
    skill, params, _ = _LIBRARIES[kind]
    db.add(params(id=effect["id"], **effect["param"]))
    db.add(skill(row["id"], row["name"], row["description"], row["effect_id"]))


def _rule_rows(value, path=""):
    if isinstance(value, dict):
        yield path, "object", None
        for key, child in value.items():
            if not isinstance(key, str):
                raise ValueError("rule keys must be strings")
            segment = key.replace("~", "~0").replace("/", "~1")
            yield from _rule_rows(child, path + "/" + segment)
    elif isinstance(value, list):
        yield path, "array", None
        for index, child in enumerate(value):
            yield from _rule_rows(child, path + "/" + str(index))
    elif type(value) is bool:
        yield path, "boolean", int(value)
    elif type(value) is int and -(2 ** 63) <= value < 2 ** 63:
        yield path, "integer", value
    elif type(value) is float and math.isfinite(value):
        yield path, "real", value
    elif isinstance(value, str):
        yield path, "text", value
    elif value is None:
        yield path, "null", None
    else:
        raise ValueError("unsupported rule value")


def write_rules(db, domain, value):
    """Replace one rule set inside the caller's definition transaction."""
    if domain not in _RULE_TABLES:
        raise ValueError("unknown rule domain")
    model = _RULE_TABLES[domain]
    db.replace_all(model, (model(key, kind, json.dumps(item, ensure_ascii=False, allow_nan=False))
                           for key, kind, item in _rule_rows(value)))


def values(fields, data):
    if not isinstance(data, dict) or set(data) != set(fields):
        raise ValueError("invalid definition fields")
    return tuple(data[field] for field in fields)
