"""出战队伍由当前编队、食堂加成和可用援军共同决定。"""

import database.character
from game import character_inventory, commander_state, friends, numeric_rules, restaurant


def compose(tx, user, helper_id, catalog):
    inventory = database.character.CharacterInventoryTransaction(tx.definition_connection())
    rules = numeric_rules.load_commander_progression(tx.definition_connection())
    level = commander_state.position(tx, user, rules).level
    equipment = character_inventory.equip_data_in_transaction(inventory, user, catalog)
    if equipment is None:
        raise LookupError("missing player formation")
    equip = equipment["equipData"]
    slots = next((table["charaList"] for table in equip["tbl_list"]
                  if table["tbl_id"] == equip["equip_tbl_id"]), None)
    if (not slots or len(slots) != character_inventory.FORMATION_SLOTS
            or all(unit["char_id"] == -1 for unit in slots)):
        raise LookupError("invalid active formation")

    restaurant.apply_battle_bonus(tx, user, equip["tbl_list"], slots)

    # GameDirector 0x78EC9C appends the tutorial ally itself. Otherwise
    # GamePause.Init 0x53866C reads index 5 even when no ally was selected.
    helper_level = 0
    if tx.tutorial_pending(user):
        return {"equip_array": slots, "user_level": level, "help_user_level": 0}
    if helper_id > 0:
        helper = tx.registered_account(helper_id)
        if not friends.is_helper(tx, user, helper):
            raise LookupError("helper unavailable")
        leader = friends.helper_leader(inventory, helper, catalog)
        helper_level = commander_state.position(tx, helper, rules).level
        tx.encounter(user, leader["char_id"])
        slots = [*slots, leader]
    else:
        slots = [*slots, character_inventory._empty_slot()]
    return {"equip_array": slots, "user_level": level, "help_user_level": helper_level}
