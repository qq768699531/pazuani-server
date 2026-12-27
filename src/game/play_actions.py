"""Signed account and inventory actions. See docs/SECONDARY_LIVE.md."""
import json
from game import character_synthesis
from game import stock_actions

from game import character_evolution
from game import character_inventory
from game import puzzle_rules
import database.activities
import database.character
import database.gacha
from game import gacha
from game import server_clock
from game import shop_catalog
from game import missions
from game import wallet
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
    if not isinstance(rows, str):
        raise ValueError("expected serialized array")
    rows = json.loads(rows)
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("invalid array")
    return rows


def _grant(tx, user, catalog, char, level=1):
    draws = database.gacha.GachaTransaction(tx.definition_connection())
    return gacha.grant_unit(draws, user, catalog, char, level=level)


def _evolution(tx, user, action, data, catalog):
    src = number(data, "em_id" if action == "evo_chara_id" else "src_id")
    inv = database.character.CharacterInventoryTransaction(tx.definition_connection())
    dst, recipe = character_evolution.available(inv, user, catalog)[src]
    row = catalog[src]
    rules = character_synthesis.load_rules(tx.definition_connection())
    if action == "evo_chara_id":
        awake = character_evolution.awakening(row, catalog[dst], number(data, "awake_lv"), rules)
        materials = character_evolution.preview_materials(inv, user, row, recipe)
        param = dict(catalog[dst]["param"])
        puzzle_rules.project_awakening(param)
        _, previous = database.gacha.GachaTransaction(tx.definition_connection()).inventory_capacity(user, dst)
        return dict(evo_chara_id=dst, material_array=materials, first_flag=previous is None,
                    look_flag=True, chara_param=param, awake_param=awake, get_grace_num=0)
    if number(data, "dst_id") != dst:
        raise ValueError("wrong evolution target")
    source_sn = number(data, "src_sn")
    unit = inv.synthesis_character(user, src, source_sn)
    if not unit or unit.get("grace") or unit.get("grace_num"):
        raise LookupError("protected or unavailable source")
    if unit["lv"] != row["param"]["em_maxlv"]:
        raise ValueError("evolution requires maximum level")
    awake = character_evolution.awakening(row, catalog[dst], unit["awake_param"]["lv"], rules)
    character_evolution.consume(inv, user, recipe, _array(data, "material_array"))
    balance = wallet.change(tx, user, money=-character_evolution.FEE)
    inv.synthesis_delete_character(user, src, source_sn)
    evolved = _grant(tx, user, catalog, dst)
    evolved["favorites"] = unit["favorites"]
    evolved["awake_param"] = awake
    evolved["skill"] = puzzle_rules.active_skills(evolved["param"], awake["lv"])
    inv.synthesis_update_character(user, dst, evolved["serial_no"], character_inventory._encode_character(evolved))
    if inv.synthesis_character_in_formation(user, src, source_sn):
        _replace_evolved_slots(inv, user, catalog, (src, source_sn), (dst, evolved["serial_no"]))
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
        inv.replace_formation(user, table, tables[table])
    character_inventory.validate_formation_costs(inv, user, catalog, changed)


def _consume_grace_materials(inv, user, materials, owned):
    for pair in materials:
        source = inv.synthesis_character(user, *pair)
        if (not source or not source.get("isGraceSynthesis") or source.get("favorites")
                or inv.synthesis_character_in_formation(user, *pair)
                or pair == (inv.starter_character(user)[0], 0)):
            raise LookupError("protected material")
        owned.update({g["em_grace_id"]: g for g in source["grace"]})
        inv.synthesis_delete_character(user, *pair)


def _equipment(tx, user, action, data, catalog):
    grace = action.startswith("grace_")
    char = number(data, "chara_id" if grace else "em_id")
    serial = number(data, "chara_serial_no" if grace else "serial_no")
    inv = database.character.CharacterInventoryTransaction(tx.definition_connection())
    unit = inv.synthesis_character(user, char, serial)
    if not unit or char not in catalog:
        raise LookupError("missing unit")
    if grace:
        ids = _array(data, "grace_id_array")
        if any(type(i) is not int or not 0 < i < 2**31 for i in ids):
            raise ValueError("invalid grace ids")
        owned = {g["em_grace_id"]: g for g in unit["grace"]}
        if action == "grace_hoju_synthesis":
            materials = {(number(data, "fox_chara_id"+n), number(data, "fox_chara_serial_no"+n))
                         for n in ("1", "2")}
            if len(materials) != 2 or (char, serial) in materials:
                raise ValueError("invalid materials")
            _consume_grace_materials(inv, user, materials, owned)
            if not ids or len(ids) > unit["grace_num"] or not set(g["em_grace_id"] for g in unit["grace"]) < set(ids):
                raise LookupError("no new grace")
        if set(ids) != set(owned) or len(ids) != len(owned):
            raise LookupError("invalid grace selection")
        unit["grace"] = [owned[i] for i in ids]
    else:
        model = number(data, "costume_change_id") + 1 if action != "costume_change_cancel" else 0
        row = catalog[char]
        if model and model not in stock_actions.costume_models(row):
            raise LookupError("unknown costume")
        unit["costume_change_id"] = model
    inv.synthesis_update_character(user, char, serial, unit)
    return {}


def handle(db, user, action, data, catalog, *, resources=None):
    with database.activities.transaction(db) as tx:
        if action.startswith("exchange_anitama"):
            return shop_catalog.exchange(tx, user, action, data, catalog, resources)
        if action.startswith("evo_"):
            return _evolution(tx, user, action, data, catalog)
        if action.startswith(("grace_", "costume_change")):
            return _equipment(tx, user, action, data, catalog)
        if action == "box_gacha_reset":
            if data.get("vc") != "63000":
                raise ValueError("invalid version")
            kind = gacha.active_panel_kind(tx.draw_configs(), server_clock.unix_seconds())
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
                     and 0 < int(code) < 2**31 and tx.account(int(code)) not in (None, user))
            return dict(result=0 if valid else 1)
        if action == "CharaParameter":
            row = catalog[number(data, "em_id")]
            if row.get("resource_only"):
                raise LookupError("unknown character")
            return row["param"]
        if action == "syn_cam":
            return character_synthesis.campaign(tx, user)
        raise LookupError("unknown action")
