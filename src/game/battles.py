"""Shared battle payloads, area IDs and transactional costs for v63000 events."""
import threading
import uuid
import random
from copy import deepcopy

from database import core
from database.activities import Activities
from game import (
    commander_state, gacha, numeric_rules, recovery, server_clock, shop_limits, tutorial_catalog, wallet,
)
from game.player import consume_item

# Battle writes can lock overlapping formation rows and empty run
# ranges even for unrelated players. Queue before taking a DB lease.
write_gate = threading.Lock()


RATES = {1: 1.0, 2: 2.5, 3: 4.0}

# The signed battle_clr request has no cam_mode. These IDs must never also
# refer to ordinary areas, even when the operator supplies a custom schedule.
BOARD_AREAS = dict(awake=62001, special=62002, sugoroku=62003, quest=62004)
BOARD_ENEMY_HP = 100
TOUGH_AREAS = {difficulty: 63000 + difficulty for difficulty in range(1, 5)}
SURVIVAL_ENEMIES = {63101: 21, 63102: 25, 63103: 29}
EVENT_AREAS = frozenset((*BOARD_AREAS.values(), *TOUGH_AREAS.values(), *SURVIVAL_ENEMIES))


def lineup(tx, user):
    """Bind the reward skills to the deployed instances before any debit."""
    selected = tx.selected_formation(user)
    if not selected:
        return []
    return [[position, char, serial, unit["lv"], unit["awake_param"]["lv"],
             unit["grace_num"], [item["em_grace_id"] for item in unit["grace"]]]
            for table, position, char, serial, unit in tx.formation_data(user)
            if table == selected[0] and unit is not None]


def resumable(tx, user, run):
    # GamePuzzle requests BP after the sequence. Only an unpaid start
    # can be replaced by a new formation, as in ordinary battles.
    return not run["settled"] and (run["paid"] or run["lineup"] == lineup(tx, user))


def snapshot_response(run, field):
    """Project the saved sequence without changing the pending run or charging again."""
    response = run["response"]
    sequence = response[field]
    missions = sequence["puzzle_mission"]
    # CPuzzleMission.writeInit reads indices 0..29 for any non-null list.
    # GameDirector.update_puzzle_mission also indexes it during PlayerAttackCalc.
    if missions is None or len(missions) == 30:
        return response
    return {**response, field: {**sequence, "puzzle_mission": None}}


def enemy(tx, user, mode, round_no, catalog):
    """Reuse previews and unfinished encounters. Rotate on victory or raid expiry."""
    slot = "enemy." + mode
    saved = tx.snapshot(user, slot)
    if saved and saved["round"] == round_no:
        if saved["char"] not in (catalog or {}):
            raise LookupError("encounter definition unavailable")
        return saved["char"]
    pool = gacha.pool_ids(catalog)
    if not pool:
        raise LookupError("no playable enemy definitions")
    previous = saved["char"] if saved else None
    candidates = [key for key in pool if key != previous] or pool
    owned = tx.ownership(user)
    char = random.choice([key for key in candidates if key not in owned] or candidates)
    tx.store(user, slot, dict(round=round_no, char=char))
    return char


def rules(tx, user):
    curve = numeric_rules.load_commander_progression(tx)
    resources = numeric_rules.load_recovery_rules(tx)
    pos = commander_state.position(tx, user, curve)
    return curve, resources, pos, commander_state.recovery_rules(pos.level, resources)


def spend(tx, user, kind=None, count=0):
    state = recovery.update_in_transaction(tx, user, rules(tx, user)[3], resource=kind, amount=count)
    if not state:
        raise LookupError("missing resources")
    return state


def use_item(db, user, payload):
    with core.transaction(db, Activities) as tx:
        item, count = payload.get("item_id"), payload.get("num")
        if type(item) is not int or not 0 <= item < 2**31 or type(count) is not int or not 1 <= count <= 99:
            raise ValueError("invalid item")
        kind = consume_item(tx, user, item, count)
        if kind != item:
            raise LookupError("inconsistent item type")
        if kind in shop_limits.EXPANSIONS:
            shop_limits.expand(tx, user, kind, count)
            return {}
        if kind == 1:
            # GameGameOver.Update 0x5379F0 consumes one REVIVAL, reloads
            # the inventory and resumes the same puzzle locally. No new debit.
            if count != 1 or not (tx.snapshot(user, "normal.battle") or tx.snapshot(user, "story.battle")):
                raise LookupError("no ongoing battle for revival")
            return {}
        if kind not in (0, 11, 12):
            raise LookupError("not a recovery item")
        spend(tx, user)
        stamina, anchor, bp, bp_anchor, *policy = tx.read(user)
        if kind == 0:
            if count != 1 or stamina >= policy[0]:
                raise LookupError("stamina full")
            stamina, anchor = policy[0], server_clock.unix_seconds()
        else:
            delta = count if kind == 11 else policy[2] - bp
            if (kind == 12 and count != 1) or delta <= 0 or bp + delta > policy[2]:
                raise LookupError("invalid refill")
            bp += delta
            if bp == policy[2]:
                bp_anchor = server_clock.unix_seconds()
        tx.save(user, stamina, anchor, bp, bp_anchor, tuple(policy))
        state = spend(tx, user)
        return dict(m_bp_rec_all=state["bp_full"], now_bp=bp, now_stamina=stamina)


def award(tx, user, money, xp):
    curve, resources, old, _ = rules(tx, user)
    wallet.change(tx, user, money=money)
    current = commander_state.award_in_transaction(tx, user, xp, curve, resources)
    state = spend(tx, user)
    # MyPageResult.ApplyLevelUp2GlobalData looks up L and L+1 for each step.
    levels = [commander_state.battle_level(number, curve, resources)
              for number in range(old.level, current.level + 1)]
    return dict(lv_param=levels, now_bp=state["bp"], now_stamina=state["stamina"])


def clear_response(status, count, money, xp, *, units=None, materials=None, earned=None):
    """Build the v63000 result from settled values; survival reports its money separately."""
    units = [] if units is None else units
    return dict(status, clr_num=count, chara_array=units, evo_item_array=[] if materials is None else materials,
                first_flag=[int(u["is_first"]) for u in units], stage_clr_bonus=None,
                survivla_get_item=[] if earned is None else earned, get_money=money, get_exp=xp,
                get_item_array=[], grace_array=[], puzzle_mission_rewward=dict(exp_rate=1, money_rate=1))


def difficulty(clears):
    return min(100, clears + 1)


def prize(level):
    return 50 + 5 * (level - 1)


def board(key):
    rng = random.Random(key)
    rows = []
    for y in range(5):
        row = []
        for x in range(6):
            colors = set(range(6))
            if x >= 2 and row[-1] == row[-2]:
                colors.discard(row[-1])
            if y >= 2 and rows[-1][x] == rows[-2][x]:
                colors.discard(rows[-1][x])
            row.append(rng.choice(sorted(colors)))
        rows.append(row)
    return [dict(block_x=row) for row in rows]


def build(catalog, char, name, level, hp, cost, rate=1.0, key=None, *, enemy_param=None, hp_now=None):
    key = key or uuid.uuid4().hex
    param = deepcopy(enemy_param if enemy_param is not None else catalog[char]["param"])
    attack = 8 + 2 * level
    defense = level-1
    # SetGameBattleData reads em_hpnow separately from BattleSlot.getHp,
    # which adds level growth to em_hpmini to determine the full bar.
    param.update(em_hpmini=hp, em_hpmax=hp, em_hpnow=hp if hp_now is None else hp_now,
                 em_maxlv=max(level, param["em_maxlv"]),
                 em_def=defense, em_cnt=max(1, 3-level//30), em_atmini=attack, em_atmax=attack, em_atrate=1.0, em_hprate=0.0)
    seq = tutorial_catalog.battle_response({"char_id": char, "lv": level}, char, param)["battleSeq"]
    seq.update(return_key=key, block_y=board(key), atk_rate=rate)
    slot = seq["battle_sequence"][0]["slot_array"][0]
    slot.update(lv=level, param=param, em_startcnt=max(1, param["em_cnt"]), boss=True,
                em_lvbalance=0, em_hpplus=0, em_atpuls=0, em_defpuls=0, skill_id0=0, skill_id1=0,
                em_drop_evo=0)
    battle = dict(stage_id=1, area_id=1, battle_id=1, mission_id=0, ctgry_id=0, bg_id=1,
                  em_lv=level, emtable_id=1, em_nummini=1, em_nummax=1, block_tableid=1,
                  game_time=60, target_id=char, break_num=0, bg_change=0, drop_drm=0.0, drop_item=0.0)
    area = dict(area_id=1, area_name=name, area_consumption=cost, area_getcharlvmini=1,
                area_getcharlvmax=1, area_ryorate=1.0, area_bossgetrate=0.0, block_startid=0,
                block_endid=0, battle_array=[battle], area_ryo=prize(level), area_getleaderlvmini=1,
                area_getleaderlvmax=1, next_open=0, gacha_free=False, bgm_id=1, boss_bgm_id=1)
    return seq, area
