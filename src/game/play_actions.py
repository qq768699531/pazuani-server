"""Signed account and inventory actions."""
# 长按进入详情不等于请求武将说明。MyPageCharaStatusDetailTask 在 0x668ED0 检查说明标记和未知状态。
from database import core
from database.activities import Activities
import database.gacha
from game import (
    character_collection, character_definitions, character_evolution, character_growth, character_inventory,
    character_synthesis, counters, friends, gacha, grace, missions, puzzle_rules, server_clock,
    shop_catalog, stock_actions, story_progress, wallet,
)
from game.event_boards import number

ACTIONS = frozenset("""
box_gacha_reset
grace_hoju_synthesis
CharaParameter costume_change costume_change_cancel evo_chara_id evo_compo
exchange_anitama exchange_anitama_execute grace_equip invitecode_check
mission_cancel_sheet mission_element_data_update mission_userdata_update
syn_cam
""".split())


def _array(data, key):
    rows = data.get(key)
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("invalid array")
    return rows


def _evolution(tx, user, action, data, catalog):
    src = number(data, "em_id" if action == "evo_chara_id" else "src_id")
    # Match sales and synthesis: reserve this save before locking the source
    # and recipe items. The preview never spends inventory or money.
    if action == "evo_compo" and not tx.save_exists(user):
        raise LookupError("player save unavailable")
    dst, recipe = character_evolution.available(tx, user, catalog)[src]
    row = catalog[src]
    rules = character_synthesis.load_rules(tx)
    if action == "evo_chara_id":
        awake = character_evolution.awakening(row, catalog[dst], number(data, "awake_lv"), rules)
        materials = character_evolution.preview_materials(tx, user, row, recipe)
        param = dict(catalog[dst]["param"])
        param.update(character_growth.player_rates(param))
        _, previous = character_inventory.inventory_capacity(tx, user, dst)
        return dict(evo_chara_id=dst, material_array=materials, first_flag=previous is None,
                    look_flag=True, chara_param=param, awake_param=awake, get_grace_num=0)
    if number(data, "dst_id") != dst:
        raise ValueError("wrong evolution target")
    source_sn = number(data, "src_sn")
    unit = character_inventory.stock_instance(tx, user, src, source_sn)
    if not unit:
        raise LookupError("unavailable source")
    # MyPageCharaEvolution 0x553250–0x553284, 0x55340C–0x553430.
    if unit["grace_num"] or unit["grace"]:
        maximum = tx.grace_capability(dst)
        if (catalog[dst]["param"]["grace_slot_get_list_id"] != -1 or not maximum
                or not len(unit["grace"]) <= unit["grace_num"] <= maximum):
            raise LookupError("evolution would lose existing grace")
    if unit["lv"] != row["param"]["em_maxlv"]:
        raise ValueError("evolution requires maximum level")
    awake = character_evolution.awakening(row, catalog[dst], unit["awake_param"]["lv"], rules)
    character_evolution.consume(tx, user, recipe, _array(data, "material_array"))
    balance = wallet.change(tx, user, money=-character_evolution.fee(row["star_level"]))
    tx.delete_character(user, src, source_sn)
    evolved = character_inventory.GrantBatch(tx, user, catalog).grant(dst, level=1)
    evolved["favorites"] = unit["favorites"]
    evolved["grace_num"] = unit["grace_num"]
    evolved["grace"] = unit["grace"]
    character_definitions.project_awake_model(awake, catalog[dst])
    evolved["awake_param"] = awake
    evolved["skill"] = puzzle_rules.active_skills(evolved["param"], awake["lv"])
    tx.update_character(user, dst, evolved["serial_no"], character_inventory.encode_character(evolved))
    if tx.in_formation(user, src, source_sn):
        _replace_evolved_slots(tx, user, catalog, (src, source_sn), (dst, evolved["serial_no"]))
    # MyPageCharaEvolution replaces user_status.ryo with this field.
    return {"ryo": balance["money"]}


def _replace_evolved_slots(inv, user, catalog, source, target):
    tables = {}
    changed = set()
    for table, pos, char, serial, _ in inv.formation_data(user):
        if pos is None:
            continue
        slots = tables.setdefault(table, [None] * character_inventory.FORMATION_SLOTS)
        if (char, serial) == source:
            char, serial = target
            changed.add(table)
        if char is not None:
            slots[pos] = dict(id=char, sn=serial)
    for table in changed:
        character_inventory.replace_formation(inv, user, table, tables[table])
    character_inventory.validate_formation_costs(inv, user, catalog, changed)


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
        grace.equip(tx, user, unit, action, data, _array(data, "grace_id_array"), catalog)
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
        if action.startswith("evo_"):
            return _evolution(tx, user, action, data, catalog)
        if action.startswith(("grace_", "costume_change")):
            return _equipment(tx, user, action, data, catalog)
        if action == "box_gacha_reset":
            kind = gacha.active_panel_kind(database.gacha.read_configs(tx), server_clock.unix_seconds())
            if kind != "box":
                raise LookupError("outside draw period")
            pool, _ = gacha.configured_pool(tx, catalog, kind)
            if not pool:
                raise LookupError("empty box pool")
            tx.store(user, kind, None)
            return {"numRemain_": min(10, len(pool))}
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
            return {**row["param"], **character_growth.player_rates(row["param"]),
                    "has_description": character_collection.has_description(row)}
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
