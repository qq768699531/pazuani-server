"""Capacity fields shared by the startup response and MyPageShopTop."""

from game import counters

# 1200 is the v63000 client's fallback. Initial limits are project settings.
ROOM_LIMIT = 1200
FRIEND_POINT_LIMIT = 99999
EVO_ITEM_LIMIT = 999
INITIAL_STORAGE = 100
INITIAL_EVO_ITEM_MAX = 99

# UserItemType.ROOM_UP_GRADE and ADD_EVO_ITEM_MAX, mypage_msg.txt 187, 191, 213.
EXPANSIONS = {
    2: ("capacity", "storage", 5, ROOM_LIMIT),
    37: ("evo_capacity", "evo_item_max", 1, EVO_ITEM_LIMIT),
}


def check_expansion(tx, user, kind, count):
    key, field, size, maximum = EXPANSIONS[kind]
    if (kind == 37 and count != 1) or saved_limits(tx, user)[field] + size * count > maximum:
        raise LookupError("expansion unavailable")
    return key, size * count


def expand(tx, user, kind, count):
    key, amount = check_expansion(tx, user, kind, count)
    counters.add(tx, user, key, amount)


def startup_limits():
    # getMaxEvoItemMax ignores val07 unless val06 (friend points) is positive.
    return {"val05": ROOM_LIMIT, "val06": FRIEND_POINT_LIMIT, "val07": EVO_ITEM_LIMIT}


def saved_limits(tx, user):
    # GlobalWork.IsStockCharaOver compares the actual count with storage.
    # A boss grant may exceed storage without purchasing an expansion.
    return {
        "storage": min(ROOM_LIMIT, INITIAL_STORAGE + tx.value(user, "capacity")),
        "evo_item_max": min(EVO_ITEM_LIMIT, INITIAL_EVO_ITEM_MAX + tx.value(user, "evo_capacity")),
    }
