"""Pure boss HP settlement using persisted remaining HP, not an assumed max HP.

Escape handling and rewards are intentionally excluded until their rules are verified.
"""

MAX_STORED_VALUE = 2 ** 63 - 1
RESULT_TYPE_SUCCESS = 1
RESULT_TYPE_FAILURE = 2


def settle_damage(remaining_hp, damage):
    if (type(remaining_hp) is not int or not 0 <= remaining_hp <= MAX_STORED_VALUE
            or type(damage) is not int or not 0 <= damage <= MAX_STORED_VALUE):
        raise ValueError("invalid boss settlement values")

    updated_hp = max(0, remaining_hp - damage)
    return {
        "result_type": RESULT_TYPE_SUCCESS if updated_hp == 0 else RESULT_TYPE_FAILURE,
        "remaining_hp": updated_hp,
    }
