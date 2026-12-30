"""Decode the v63000 character synthesis request without deciding game rules."""

import json


MAX_INT = 2 ** 31 - 1
IDENTITY_FIELDS = frozenset(("user_id", "session_id", "device_id"))


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate synthesis field")
        result[key] = value
    return result


def _identity(value):
    if (not isinstance(value, dict) or set(value) != {"char_id", "serial_no"}
            or any(type(value[key]) is not int or not 0 <= value[key] <= MAX_INT
                   for key in ("char_id", "serial_no"))):
        raise ValueError("invalid synthesis character identity")
    return value["char_id"], value["serial_no"]


def decode(payload):
    if (not isinstance(payload, dict)
            or set(payload) - IDENTITY_FIELDS != {"synth_json"}
            or not isinstance(payload["synth_json"], str)):
        raise ValueError("invalid synthesis request")
    try:
        data = json.loads(payload["synth_json"], object_pairs_hook=_object)
    except (ValueError, RecursionError):
        raise ValueError("invalid synthesis JSON") from None
    if (not isinstance(data, dict) or set(data) != {"char_id", "serial_no", "material"}
            # Android 6.3.0 UICommonCharaList.MATERIAL_NUM.
            or not isinstance(data["material"], list) or not 1 <= len(data["material"]) <= 5):
        raise ValueError("invalid synthesis data")
    target = _identity({"char_id": data["char_id"], "serial_no": data["serial_no"]})
    materials = [_identity(item) for item in data["material"]]
    if target in materials or len(materials) != len(set(materials)):
        raise ValueError("duplicate synthesis character")
    return target, materials
