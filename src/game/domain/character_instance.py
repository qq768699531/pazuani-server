"""Edits to an owned character, independent of persistence and revision checks."""

from . import numeric_rules


def apply_edits(data, edits, current, progression, awakening_limit):
    if not set(edits) <= set(current["values"]):
        raise ValueError("instance field is not initialized")
    _edit_level(edits, current, progression, data)
    _edit_instance_flags(edits, data, current)
    _edit_awakening(edits, data, awakening_limit)


def _edit_level(edits, current, rules, data):
    if "lv" in edits or "exp" in edits:
        maximum = current["max_level"]
        if maximum is None:
            raise LookupError("character level definition unavailable")
        table = numeric_rules.unit_table(data["param"])
        if "lv" in edits:
            numeric_rules.validate_character_level(edits["lv"], rules, maximum)
        if "exp" in edits:
            level = numeric_rules.character_level_for_total_experience(edits["exp"], rules, maximum, table=table)
            if "lv" in edits and edits["lv"] != level:
                raise ValueError("character level and total experience disagree")
            data["exp"], data["lv"] = edits["exp"], level
        else:
            data["lv"] = edits["lv"]
            data["exp"] = numeric_rules.character_cumulative_experience_for_level(
                data["lv"], rules, maximum, table=table)


def _edit_instance_flags(edits, data, current):
    if "favorites" in edits:
        if type(edits["favorites"]) is not int or edits["favorites"] not in (0, 1):
            raise ValueError("invalid instance favorites")
        data["favorites"] = edits["favorites"]
    if "new_flag" in edits:
        if type(edits["new_flag"]) is not bool:
            raise ValueError("invalid instance new flag")
        data["new_flag"] = edits["new_flag"]
    if "isGraceSynthesis" in edits:
        if type(edits["isGraceSynthesis"]) is not bool:
            raise ValueError("invalid grace material flag")
        data["isGraceSynthesis"] = edits["isGraceSynthesis"]
    if "grace_num" in edits:
        maximum = current["grace_max"]
        value = edits["grace_num"]
        if type(value) is not int or maximum is None or not 0 <= value <= maximum:
            raise ValueError("invalid grace slot count")
        if value < len(data.get("grace", [])):
            raise ValueError("grace slots below equipped effects")
        data["grace_num"] = value


def _edit_awakening(edits, data, maximum):
    if "awake_lv" in edits:
        value = edits["awake_lv"]
        if type(value) is not int or not 0 <= value <= maximum:
            raise ValueError("invalid awakening level")
        data["awake_param"]["lv"] = value
        data["awake_param"]["lv_max"] = value == maximum
    for field in ("hp_up", "atk_up", "rec_up"):
        if field in edits:
            if type(edits[field]) is not int or not 0 <= edits[field] <= numeric_rules.MAX_CLIENT_INT:
                raise ValueError("invalid awakening attribute")
            data["awake_param"][field] = edits[field]
