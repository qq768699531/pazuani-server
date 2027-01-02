"""Signed account and inventory actions."""
# 长按进入详情不等于请求武将说明。MyPageCharaStatusDetailTask 在 0x668ED0 检查说明标记和未知状态。
from database import core
from database.activities import Activities
from game import (
    character_definitions, character_evolution, character_inventory,
    character_synthesis, counters, friends, gacha, grace, missions, server_clock,
    shop_catalog, stock_actions, story_progress,
)
from game.request_fields import array, number

ACTIONS = frozenset("""
box_gacha_reset
grace_hoju_synthesis
CharaParameter costume_change costume_change_cancel evo_chara_id evo_compo
exchange_anitama exchange_anitama_execute grace_equip invitecode_check
mission_cancel_sheet mission_element_data_update mission_userdata_update
syn_cam
""".split())


def _equipment(tx, user, action, data, catalog, *, preview=False):
    is_grace = action.startswith("grace_")
    char = number(data, "chara_id" if is_grace else "em_id")
    serial = number(data, "chara_serial_no" if is_grace else "serial_no")
    # Lock the save before any recipient or material nodes, as in synthesis.
    # Two recipients may compete for the same foxes in opposite panel order.
    if not tx.save_exists(user):
        raise LookupError("player save unavailable")
    unit = character_inventory.stock_instance(tx, user, char, serial)
    if not unit or char not in catalog or char in grace.FOX_IDS:
        raise LookupError("missing or ineligible unit")
    if is_grace:
        grace.equip(tx, user, unit, action, data, array(data, "grace_id_array"), catalog)
    else:
        model = number(data, "costume_change_id") + 1 if action != "costume_change_cancel" else 0
        row = catalog[char]
        if model:
            # UpdateCostumeChangeButton (0x662778–0x6627D8) excludes both
            # the current appearance and the one shown without a costume.
            awake = unit["awake_param"].copy()
            character_definitions.project_awake_model(awake, row)
            natural = awake["awake_model_id"] if awake["awake_model_id"] > 1 else row["model_id"]
            if model not in stock_actions.costume_models(row) or model == natural:
                raise LookupError("no changeable appearance")
            if model == unit.get("costume_change_id"):
                if action == "costume_change":
                    return {}  # The client can resend the same ticket request.
                raise LookupError("appearance already set")
            if preview:
                return char, serial, model - 1
            # 0x6602CC sends the ticket request only for a positive balance.
            # With zero tickets the client uses the separate billing receipt.
            if action == "costume_change":
                tickets = tx.value(user, stock_actions.COSTUME_TICKET)
                if tickets < 1:
                    raise LookupError("missing costume change ticket")
                counters.put(tx, user, stock_actions.COSTUME_TICKET, tickets - 1)
        unit["costume_change_id"] = model
    tx.update_character(user, char, serial, character_inventory.encode_character(unit))
    return {}


def costume_order(tx, user, data, catalog, *, apply):
    return _equipment(tx, user, "costume_change_bill", data, catalog, preview=not apply)


def handle(db, user, action, data, catalog, *, resources=None):
    with core.transaction(db, Activities) as tx:
        if action.startswith("exchange_anitama"):
            return shop_catalog.exchange(tx, user, action, data, catalog, resources)
        if action == "evo_chara_id":
            return character_evolution.preview(tx, user, catalog, data)
        if action == "evo_compo":
            # MyPageCharaEvolution replaces user_status.ryo with this field.
            return {"ryo": character_evolution.evolve(tx, user, catalog, data)}
        if action.startswith(("grace_", "costume_change")):
            return _equipment(tx, user, action, data, catalog)
        if action == "box_gacha_reset":
            return gacha.reset_box(tx, user, catalog)
        if action.startswith("mission_"):
            return missions.acknowledge(tx, user, action, data)
        if action == "invitecode_check":
            code = data.get("invite_code")
            valid = (isinstance(code, str) and code.isascii() and code.isdecimal() and len(code) <= 10
                     and 0 < int(code) < 2**31 and friends.account(tx, int(code)) not in (None, user))
            return dict(result=0 if valid else 1)
        if action == "CharaParameter":
            row = catalog[number(data, "em_id")]
            if row.get("resource_only"):
                raise LookupError("unknown character")
            return character_definitions.player_parameters(row)
        if action == "syn_cam":
            return character_synthesis.campaign(tx, user)
        raise LookupError("unknown action")


def view(db, user, action, data, catalog):
    # Invitations persist the daily selection; mission sheets may allocate a public ID.
    with core.transaction(db, Activities, write=action in ("moba_req", "mission")) as tx:
        if action == "shop_item":
            return {"shop_items": shop_catalog.items(tx)}
        if not tx.save_exists(user):
            raise LookupError("missing save")
        if action == "shop_lucky_bag":
            return shop_catalog.bags(tx, user, server_clock.unix_seconds())
        if action == "shop_lucky_bag_contents":
            return shop_catalog.contents(tx, user, number(data, "bag_id"), server_clock.unix_seconds())
        if action == "moba_req":
            return {"moba_num": friends.record_invitations(tx, user, data)}
        if action == "mission":
            return missions.sheet(tx, user)
        if action == "evo_chara":
            routes = character_evolution.available(tx, user, catalog)
            return {"em_id_array": [{"em_id": k} for k in sorted(routes)]}
        if action == "adv_part_chara_get":
            return story_progress.acquired(db, user, data, tx.ownership(user), catalog)
        raise LookupError("unknown view")
