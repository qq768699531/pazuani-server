"""出战编队和饭屋共用的槽位定义。"""

FORMATION_SLOTS = 5
LEADER_SLOT = (0, 0)


def starter_slots(char, serial):
    slots = [None] * FORMATION_SLOTS
    slots[LEADER_SLOT[1]] = dict(id=char, sn=serial)
    return slots
