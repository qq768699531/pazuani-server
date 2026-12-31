"""v63000 exploration, board and awakening event battle lifecycles."""

from contextlib import nullcontext

from database import core
from database.activities import Activities
from game import (
    battle_drops, battles, counters, event_boards, event_views, friends, gifts, puzzle_rules, quest_maps,
)
from game.domain.formation import FORMATION_SLOTS

ACTIONS = frozenset("""
awake_event awake_event_reward awake_event_special awake_event_special_reward
awake_event_start awake_event_special_start use_bp_awake_event explorer_event_start
quest quest_board quest_charge quest_event_start quest_event_start_symbol_encount quest_init quest_open_door
quest_user_add_present quest_user_get_present quest_user_move quest_user_update quest_user_update_for_lose
quest_user_update_for_result quest_user_update_symbol_encount use_bp_quest
sugoroku sugoroku_dice_throw_again sugoroku_event_start sugoroku_user_add_present
sugoroku_user_get_present sugoroku_user_update use_bp_sugoroku
""".split())

AREA = battles.BOARD_AREAS
START = dict(awake_event_start="awake", awake_event_special_start="special",
             sugoroku_event_start="sugoroku", quest_event_start="quest",
             quest_event_start_symbol_encount="quest")


def awake_mode(tx, user, catalog):
    if not catalog:
        return 0

    def published(mode):
        return all(gifts.available(key, catalog.get(key)) for key in event_views.AWAKE[mode])

    if tx.value(user, "awake.claimed.21") and published("special"):
        return 2
    return int(published("awake"))


# MyPageCockpit (0x5C1300) 分别读取双六与探索的未领数量。角标只读，不触发地图加载。
def home(tx, user, catalog, db, assets=None):
    # MyPageArmyStart.getCommunicationClass uses mode 2 for the special lineup.
    fields = dict(insessionAwakeEvent=0, sugoroku_id=0, quest_id=0)
    if not catalog:
        return fields

    fields["insessionAwakeEvent"] = awake_mode(tx, user, catalog)
    if all(gifts.available(key, catalog.get(key)) for key in (21, 29)):
        fields["sugoroku_id"] = 1
    try:
        config, param, _, _ = quest_maps.current(db, tx, user, assets)
        param = quest_maps.entry(db, tx, user, config, param, catalog, assets)
    except LookupError:
        return fields
    if not param["is_outside_period"]:
        fields["quest_id"] = param["quest_id"]
    return fields


def _base_rewards():
    return battles.prize(1), 10


def _sequence(catalog, mode, target, hp_now):
    name = {"awake": "覚醒合戦", "special": "覚醒合戦", "sugoroku": "すごろく", "quest": "クエスト"}[mode]
    waves = [21, target] if mode == "sugoroku" else [target]
    for i, char in enumerate(waves, 1):
        if not gifts.available(char, catalog.get(char)):
            raise LookupError("unpublished event unit")
        # GameDirector reads the guard's remaining HP separately from its maximum.
        part, area = battles.build(catalog, char, name, 1, battles.BOARD_ENEMY_HP,
                                   0 if mode == "quest" else 1, hp_now=hp_now)
        slot = part["battle_sequence"][0]["slot_array"][0]
        slot["boss"] = i == len(waves)
        slot["param"]["em_race"] = 1
        if mode == "sugoroku":
            # GameCockpit applies skill rates per enemy before adding pause totals.
            money, xp = _base_rewards() if slot["boss"] else (0, 0)
            slot["param"].update(em_money=money, em_exp=xp)
        area["area_id"] = AREA[mode]
        area["battle_array"][0].update(battle_id=i, area_id=AREA[mode])
        if i == 1:
            sequence, preview = part, area
        else:
            sequence["battle_sequence"].extend(part["battle_sequence"])
            preview["battle_array"].extend(area["battle_array"])
    if mode in event_views.AWAKE:
        preview["battle_array"][0]["drop_drm"] = 1.0
        sequence["battle_sequence"][0]["drop_array"].append(
            dict(type=battle_drops.DARUMA_N, slot=0, val1=target, val2=1))
        return dict(battleSeq=sequence, areaParam=preview, advPartId=0, afterBattleAdvPartId=0)
    return dict(m_battle_sequence=sequence, m_area_param=preview)


def _start(db, tx, user, action, data, catalog):
    mode = START[action]
    if data.get("cam_mode") is not True or not tx.party_members(user, FORMATION_SLOTS):
        raise LookupError("invalid event start")
    if mode != "quest" and event_boards.number(data, "area_id") != AREA[mode]:
        raise LookupError("unknown area")
    helper = data.get("help_user_id")
    if type(helper) is not int or not -1 <= helper < 2**31:
        raise LookupError("invalid helper ID")
    if helper > 0 and not friends.is_helper(tx, user, tx.registered_account(helper)):
        raise LookupError("invalid helper")
    encounter = None
    if mode == "quest":
        encounter = quest_maps.encounter(db, tx, user, action, data)
        char = encounter["char"]
    elif mode == "sugoroku":
        if (event_boards.number(data, "em_sugoroku_id") != 1 or not tx.value(user, "sugoroku.joined")
                or any(tx.value(user, key) for key in ("sugoroku.left", "sugoroku.again", event_boards.DICE))):
            raise LookupError("finish previous roll first")
        char = 29
    else:
        char = event_views.target(tx, user, mode, catalog)
    run = tx.snapshot(user, "board.battle")
    if run and battles.resumable(tx, user, run):
        if run["action"] == action and run["helper"] == helper and run["encounter"] == encounter:
            return battles.snapshot_response(run, "battleSeq" if mode in event_views.AWAKE else "m_battle_sequence")
        if run["mode"] == "quest":
            raise LookupError("finish quest encounter first")
    if not encounter and not battles.spend(tx, user)["bp"]:
        raise LookupError("insufficient battle points")
    response = _sequence(catalog, mode, char, encounter["hp"] if encounter else None)
    seq = response["battleSeq" if mode in event_views.AWAKE else "m_battle_sequence"]
    bonus_material = None
    if encounter and encounter["material"]:
        # QUEST_BOSS reuses a blackened sprite in a second wave. GameCockpit
        # records one drop per slot. Use MyPageResult's separate first-win UI.
        drop = dict(chance=100, wave=1, slot=0)
        if encounter["recruit"] is not None:
            drop["char_id"] = encounter["recruit"]
            bonus_material = battle_drops.material_bonus(tx, encounter["material"])
        else:
            drop["material_id"] = encounter["material"]
        row = dict(area_id=AREA[mode], drops=[drop])
        preview, = response["m_area_param"]["battle_array"]
        preview["drop_drm"] = battle_drops.rate(row, 1)
        preview["drop_item"] = battle_drops.rate(row, 1, material=True)
        battle_drops.prepare(tx, user, row, seq, catalog)
        battle_drops.debit(tx, user, AREA[mode])
    for wave in seq["battle_sequence"]:
        for slot in wave["slot_array"]:
            tx.encounter(user, slot["chara_id"])
    battle_drops.check_capacity(tx, user, seq, catalog, bonus_material=bonus_material)
    support = friends.support_offer(tx, user, helper)
    run = dict(mode=mode, action=action, helper=helper, key=seq["return_key"], area=AREA[mode],
               settled=False, paid=bool(encounter), response=response, encounter=encounter, bonus_material=bonus_material,
               support=support, skill_rates=friends.battle_rates(tx, user, catalog, support))
    if mode == "sugoroku":
        run["dice_bonuses"] = event_boards.dice_bonuses(tx, user, catalog, support)
    if not run["paid"]:
        run["lineup"] = battles.lineup(tx, user)
    tx.store(user, "board.battle", run)
    return response


def _pay(tx, user, action, catalog):
    run = tx.snapshot(user, "board.battle")
    modes = ("sugoroku",) if action == "use_bp_sugoroku" else event_views.AWAKE
    if not run or run["mode"] not in modes or not battles.resumable(tx, user, run):
        raise LookupError("no matching event battle")
    if not run["paid"]:
        if run["mode"] in event_views.AWAKE:
            battle_drops.check_capacity(tx, user, run["response"]["battleSeq"], catalog)
        state = battles.spend(tx, user, "bp", 1)
        run["paid"] = True
        tx.store(user, "board.battle", run)
    else:
        state = battles.spend(tx, user)
    return {"m_bp_rec_all": state["bp_full"]}


def quest_stamina(tx, user, payload):
    # The exploration step is the ticket. Never charge morale on top of it.
    run = tx.snapshot(user, "board.battle")
    if (not run or run["mode"] != "quest" or run["settled"] or not run["paid"]
            or payload.get("area_id") != run["area"] or type(payload.get("use_stamina")) is not int
            or payload["use_stamina"] not in (-1, 0)):
        raise LookupError("no quest encounter")
    return {}


def clear(tx, user, payload, catalog):
    if not tx.save_exists(user):
        raise LookupError("missing save")
    run = tx.snapshot(user, "board.battle")
    area = payload["area_id"]
    if not run or not run["paid"] or run["area"] != area or run.get("lost"):
        raise LookupError("missing paid event")
    mode = run["mode"]
    flags = dict(b_survival=0, b_sugoroku=int(mode == "sugoroku"))
    if mode == "sugoroku":
        flags["sugoroku_id"] = 1
    if any(type(payload.get(k)) is not int or payload[k] != v for k, v in flags.items()):
        raise LookupError("wrong event flags")
    if run["settled"]:
        return run["clear"]
    units, materials = [], []
    bonus = None
    if mode in event_views.AWAKE:
        units, materials = battle_drops.grant(tx, user, run["response"]["battleSeq"], catalog)
    elif mode == "sugoroku":
        event_boards.roll(tx, user, run["dice_bonuses"])
    else:
        quest_maps.win(tx, user, run)
        if run["encounter"]["material"]:
            units, materials = battle_drops.grant(tx, user, run["response"]["m_battle_sequence"], catalog,
                                                 bonus_material=run["bonus_material"])
            if run["bonus_material"] is not None:
                item, = materials
                materials = []
                bonus = dict(type=3, icon_id=item["icon_id"], attribute=0, name=item["evolveitem_name"], num=1)
    money, xp = puzzle_rules.rewards(run, *_base_rewards())
    status = battles.award(tx, user, money, xp)
    count = counters.add(tx, user, mode+".wins", 1)
    result = dict(status, clr_num=count, chara_array=units, evo_item_array=materials,
                  first_flag=[int(u["is_first"]) for u in units], stage_clr_bonus=bonus,
                  survivla_get_item=[], get_money=money, get_exp=xp, get_item_array=[], grace_array=[],
                  puzzle_mission_rewward=dict(exp_rate=1, money_rate=1))
    # MyPageResult.Update 0x5EEDF4 / 0x5F0A68 also enters the support screen
    # after an event victory. A repeated clear above must not renew this receipt.
    friends.record_support(tx, user, run["support"])
    run.update(settled=True, clear=result)
    tx.store(user, "board.battle", run)
    tx.store(user, "battle.mission", dict(key=run["key"], area=area))
    return result


def handle(db, user, action, data, catalog, *, assets=None):
    gate = battles.write_gate if action in START or action in ("use_bp_awake_event", "use_bp_sugoroku") else nullcontext()
    with gate, core.transaction(db, Activities) as tx:
        other = data.get("help_user_id") if action in START else None
        if action in ("quest_user_add_present", "sugoroku_user_add_present"):
            other = data.get("send_user_id" if action == "quest_user_add_present" else "friend_id")
            if type(other) is not int or not 0 < other < 2**31:
                raise LookupError("invalid present recipient")
        friends.lock_participants(tx, user, other)
        if tx.tutorial_pending(user):
            raise LookupError("finish tutorial first")
        try:
            if action in START:
                return _start(db, tx, user, action, data, catalog)
            if action in ("use_bp_awake_event", "use_bp_sugoroku"):
                return _pay(tx, user, action, catalog)
            if action.startswith("awake_event"):
                mode = "special" if "special" in action else "awake"
                return event_views.handle(tx, user, mode, AREA[mode], action.endswith("_reward"), catalog)
            if action.startswith("sugoroku"):
                return event_boards.handle(tx, user, action, data, catalog, AREA["sugoroku"])
            return quest_maps.handle(db, tx, user, action, data, catalog, assets)
        except ValueError as exc:
            raise LookupError("invalid event data") from exc
