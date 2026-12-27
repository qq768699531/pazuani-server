"""Local account and collection actions backed by server-owned inventory."""
import json
from game import battles
from game import character_synthesis
import uuid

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
box_gacha_reset costume_change_bill costume_change_bill_apply costume_change_bill_unity
grace_hoju_synthesis unlock_keybattle
CharaParameter boss_get_persuasion costume_change costume_change_cancel evo_chara_id evo_compo
exchange_anitama exchange_anitama_execute explorer_event_start grace_equip invitecode_check
mission_cancel_sheet mission_element_data_update mission_userdata_update stock_add
sugoroku_dice_throw_again survival_reward survival_stage syn_cam
""".split())


def _array(data, key):
    rows = data.get(key)
    if isinstance(rows, str):
        rows = json.loads(rows)
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("invalid array")
    return rows


def _grant(tx, user, catalog, char, level=1):
    draws = database.gacha.GachaTransaction(tx.definition_connection())
    return gacha.grant_unit(draws, user, catalog, char, level=level)


# prices and contents are provisional. EPage uses 0/1/2.
# Execute carries only em_id, so item offers need distinct IDs across all tabs.
_EVOLUTION_OFFER = 1_000_001
_ITEM_BASE = 2_000_000
_MATERIAL = (4, 8, 0, 0, "進化素材", "交換所の進化素材")
_PRICE = 50


# Verified against the dedicated exchange artwork. Keys are model IDs, not offer IDs.
_EXCHANGE_PICTURES = {
    7628: "character_37", 7632: "character_39", 7634: "character_43",
    8155: "character_44", 8412: "character_49", 8642: "character_50",
}


def _offers(catalog, resources):
    offers = {}
    for kind, name, _ in shop_catalog.ITEMS:
        offers[_ITEM_BASE + kind] = (2, kind, name, shop_catalog.ICONS[kind], 0, 0)
    offers[_EVOLUTION_OFFER] = (1, _EVOLUTION_OFFER, _MATERIAL[4], _MATERIAL[1], 0, 0)
    by_model = {}
    for key in sorted(gacha.pool_ids(catalog)):
        if key not in offers:
            by_model.setdefault(catalog[key]["model_id"], key)
    for model, picture in _EXCHANGE_PICTURES.items():
        char = by_model.get(model)
        if char is None:
            continue
        if resources is not None and resources.configured:
            from game.resource_catalog import ROOT_PATH
            if f"{ROOT_PATH}/Android/UI/img_kakeracharacter/{picture}.assetbundle" not in resources.files:
                continue
        param = catalog[char]["param"]
        offers[char] = (0, char, param["em_name"], model,
                        param["em_attribute"], param["rarity_id"])
    return offers


def _exchange(tx, user, action, data, catalog, resources):
    offers = _offers(catalog, resources)
    if action == "exchange_anitama_execute":
        key = number(data, "em_id")
        if key not in offers:
            raise LookupError("unknown offer")
        page, item, name, icon, _, _ = offers[key]
        after = wallet.change(tx, user, anitama=-_PRICE)
        if page == 0:
            _grant(tx, user, catalog, item)
        elif page == 1:
            row = tx.evolution_item_details(user, item)
            if row is None:
                tx.add_gift_item(user, item, 1, server_clock.unix_seconds(), _MATERIAL)
            elif row[1:] != _MATERIAL or row[0] >= 2**31 - 1:
                raise LookupError("incompatible evolution item or quantity")
            else:
                tx.set_gift_item_count(user, item, row[0] + 1)
        else:
            tx.grant_item(user, item, name, 1, icon)
        tx.add(user, f"exchange.{key}", 1)
        return dict(anitama=_PRICE, new_anitama=after["anitama"])

    page = number(data, "exchange_type", 0)
    if page not in (0, 1, 2):
        raise ValueError("invalid exchange page")
    items = []
    for key, (tab, item, name, icon, attribute, rare) in offers.items():
        if tab != page:
            continue
        count = tx.value(user, f"exchange.{key}")
        # CPanelBase.setRemain hides the counter only for negative limits.
        items.append(dict(em_id=key, em_price=_PRICE, em_exchange_type=page, em_item_type=page + 1,
                          em_item_id=item, em_item_level=1, em_item_awake=0, em_item_num=1,
                          em_item_limit=-1, em_item_rank=1, item_exchange_num=count, start_date=1,
                          end_date=2147483647, attribute=attribute, rare=rare,
                          icon_id=icon, sort_id=len(items) + 1, new_flag=not count,
                          name=name, em_picture_name=_EXCHANGE_PICTURES[icon] if page == 0 else ""))
    return dict(m_exchange_list=items, m_user_anitama=(tx.wallet_balance(user) or (0, 0))[1])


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
        if any(type(i) is not int for i in ids):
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
        if model and (row.get("resource_only") or model not in (
                row["model_id"], row["awake_model_id"], row.get("costume_model_id"))):
            raise LookupError("unknown costume")
        if action == "costume_change_bill":
            order = dict(id="local-"+uuid.uuid4().hex, em_id=char, serial_no=serial,
                         costume_change_id=data["costume_change_id"])
            tx.store(user, "costume_bill", order)
            return {"id": order["id"]}
        unit["costume_change_id"] = model
        tx.store(user, "costume_bill", None)
    inv.synthesis_update_character(user, char, serial, unit)
    return {}


def _mission(tx, user, action, data):
    if action == "mission_cancel_sheet":
        if number(data, "difficulty") != 1:
            raise LookupError("unknown difficulty")
        for key, _, _ in missions.GOALS:
            tx.put(user, key, 0)
        tx.put(user, "lines", 0)
        tx.put(user, "sheet_seen", 0)
    elif action == "mission_element_data_update":
        index = number(data, "em_pos_no")
        if index >= len(missions.GOALS) or number(data, "em_mission_id") != index+1:
            raise LookupError("unknown goal")
        key, _, _ = missions.GOALS[index]
        tx.put(user, "seen."+key, tx.value(user, key))
    else:
        if number(data, "em_difficulty") != 1:
            raise LookupError("unknown difficulty")
        tx.put(user, "sheet_seen", 1)
    return {}


def handle(db, user, action, data, catalog, *, resources=None):
    with database.activities.transaction(db) as tx:
        if action.startswith("exchange_anitama"):
            return _exchange(tx, user, action, data, catalog, resources)
        if action.startswith("evo_"):
            return _evolution(tx, user, action, data, catalog)
        if action in ("costume_change_bill_apply", "costume_change_bill_unity"):
            order = tx.snapshot(user, "costume_bill")
            if not order or data.get("transaction_id") != order["id"]:
                raise LookupError("unknown costume order")
            result = _equipment(tx, user, "costume_change", order, catalog)
            tx.put(user, "costume.closed." + order["id"], 1)
            return result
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
        if action == "unlock_keybattle":
            stage = number(data, "val00")
            if stage != 1:
                return {"iResultNo": 1}
            tx.put(user, "explorer", 1)
            return {"iResultNo": 0}
        if action.startswith("mission_"):
            return _mission(tx, user, action, data)
        if action == "invitecode_check":
            code = data.get("invite_code")
            valid = (isinstance(code, str) and code.isascii() and code.isdecimal() and len(code) <= 10
                     and 0 < int(code) < 2**31 and tx.account(int(code)) not in (None, user))
            return dict(result=0 if valid else 1)
        if action == "stock_add":
            if (number(data, "chara_id"), number(data, "chara_lv")) != (381, 13):
                raise LookupError("unknown grant")
            if not tx.value(user, "evo_tutorial"):
                _grant(tx, user, catalog, 381, 13)
                tx.put(user, "evo_tutorial", 1)
            return {}
        if action == "boss_get_persuasion":
            item, char = number(data, "itemNo"), number(data, "charId")
            if item not in (5, 6, 7) or tx.consume(user, item, 1) != item:
                raise LookupError("invalid persuasion")
            _grant(tx, user, catalog, char, number(data, "charLv", 1))
            return {"success": True}
        if action == "CharaParameter":
            return catalog[number(data, "em_id")]["param"]
        if action == "syn_cam":
            return character_synthesis.campaign(tx, user)
        if action == "explorer_event_start":
            if number(data, "area_id") != 1:
                raise LookupError("unknown area")
            tx.put(user, "explorer", 1)
            return {}
        if action == "sugoroku_dice_throw_again":
            if number(data, "sugoroku_id") != 1 or not tx.value(user, "dice"):
                raise LookupError("no active roll")
            return {"dice_no_table": list(range(1, 7))}
        if action == "survival_stage":
            return dict(em_difficulty=1, em_stage_num=1, em_stage_no=[1])
        if action == "survival_reward":
            wins = tx.value(user, "survival.wins")
            money = battles.prize(battles.difficulty(wins))
            return dict(em_id=1, em_data=[dict(em_times=wins+1, em_stage_num=1, em_item_type=9,
                                             em_id=0, em_level=0, em_awake=0, em_num=money, em_name=f"{money}両")])
        raise LookupError("unknown action")
