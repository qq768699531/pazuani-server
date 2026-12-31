"""出战队伍由当前编队、食堂加成和可用援军共同决定。"""

from database import core
from database.restaurant import RestaurantTransaction
from game import character_definitions, character_inventory, commander_state, friends, numeric_rules, player, restaurant
from game import tutorial_catalog


class MissingCatalog(LookupError):
    pass


def compose(db, user, helper_id, discovery, big_boss, catalog):
    # Snapshot reads avoid locking both players' inventories. Only encounter() writes.
    with core.transaction(db, RestaurantTransaction, write=False) as tx:
        if player.supported_in_transaction(tx, user) is None:
            return None
        if (any(type(value) is not int or not -(2 ** 31) <= value < 2 ** 31
                for value in (helper_id, discovery)) or type(big_boss) is not bool):
            raise ValueError("help and discovery must be 32-bit integers; big_boss must be boolean")
        if not catalog:
            raise MissingCatalog
        rules = numeric_rules.load_commander_progression(tx)
        level = commander_state.position(tx, user, rules).level
        equipment = character_inventory.equip_data_in_transaction(tx, user, catalog)
        if equipment is None:
            raise LookupError("missing player formation")
        equip = equipment["equipData"]
        slots = next((table["charaList"] for table in equip["tbl_list"]
                      if table["tbl_id"] == equip["equip_tbl_id"]), None)
        if (not slots or len(slots) != character_inventory.FORMATION_SLOTS
                or all(unit["char_id"] == -1 for unit in slots)):
            raise LookupError("invalid active formation")

        character_inventory.check_team_cost(slots, commander_state.limits(level, rules)["pl_maxcost"])
        restaurant.apply_battle_bonus(tx, user, equip["tbl_list"], slots)

        # GameDirector 0x78EC9C appends the tutorial ally itself. Otherwise
        # GamePause.Init 0x53866C reads index 5 even when no ally was selected.
        helper_level = 0
        if tx.tutorial_pending(user):
            tutorial_catalog.fill_party(slots, catalog, character_definitions.values(tx))
            return {"equip_array": slots, "user_level": level, "help_user_level": 0}
        if helper_id > 0:
            helper = tx.registered_account(helper_id)
            if not friends.is_helper(tx, user, helper):
                raise LookupError("helper unavailable")
            leader = friends.helper_leader(tx, helper, catalog)
            helper_level = commander_state.position(tx, helper, rules).level
            tx.encounter(user, leader["char_id"])
            slots = [*slots, leader]
        else:
            slots = [*slots, character_inventory._empty_slot()]
        return {"equip_array": slots, "user_level": level, "help_user_level": helper_level}
