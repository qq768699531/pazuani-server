"""Capacity fields shared by the startup response and MyPageShopTop."""

# 1200 is the v63000 client's fallback. Other values are local display
# defaults until expansion purchases and per-player capacities are persisted.
ROOM_LIMIT = 1200
FRIEND_POINT_LIMIT = 99999
EVO_ITEM_LIMIT = 999
INITIAL_STORAGE = 100
INITIAL_EVO_ITEM_MAX = 99


def startup_limits():
    # getMaxEvoItemMax ignores val07 unless val06 (friend points) is positive.
    return {"val05": ROOM_LIMIT, "val06": FRIEND_POINT_LIMIT, "val07": EVO_ITEM_LIMIT}


def player_limits(stock_count):
    # Existing local saves may already hold more than the initial capacity.
    return {"storage": max(INITIAL_STORAGE, stock_count), "evo_item_max": INITIAL_EVO_ITEM_MAX}

def saved_limits(tx, user, stock_count):
    limits = player_limits(stock_count)
    limits["storage"] = max(limits["storage"], min(ROOM_LIMIT, INITIAL_STORAGE + tx.value(user, "capacity")))
    limits["evo_item_max"] = min(EVO_ITEM_LIMIT, INITIAL_EVO_ITEM_MAX + tx.value(user, "evo_capacity"))
    return limits
