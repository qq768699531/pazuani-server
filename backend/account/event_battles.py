"""One local course per event, using the distinct v63000 response envelopes."""
import battles
import puzzle_rules
import database.activities
import wallet

ACTIONS = frozenset("""awake_event_reward awake_event_special_reward awake_event_special_start awake_event_start use_bp_awake_event
quest_event_start quest_event_start_symbol_encount quest_user_update_for_lose quest_user_update_for_result
quest_user_update_symbol_encount sugoroku_event_start survival_area_clear survival_event_start
survival_user_update tough_enemy_event_start tough_enemy_ready tough_enemy_useBp tough_enemy_user_update
""".split())


def _mode(action):
    return "awake" if "awake" in action else action.split("_")[0]


def _course(tx, user, mode):
    if mode == "survival":
        row = dict(m_difficulty=1, m_times=tx.value(user, "survival.wins"), m_stage_num=1)
    else:
        row = dict(m_difficulty=1, m_now_hp=tx.value(user, "tough.hp", 500),
                   m_kill_cnt=tx.value(user, "tough.wins"))
    return {"m_course_data": [row], "m_" + ("survival" if mode == "survival" else "tough_enemy") + "_id": 1}


def _reserve(tx, user, mode, cost):
    if type(cost) is not int or cost not in battles.RATES:
        raise ValueError("invalid bp")
    key = mode + ".reserved"
    previous = tx.value(user, key)
    if previous and previous != cost:
        raise LookupError("different pending cost")
    state = battles.spend(tx, user) if previous else battles.spend(tx, user, "bp", cost)
    tx.put(user, key, cost)
    return {"m_bp_rec_all": state["bp_full"]}


def abandon(tx, user, run):
    # Changing modes forfeits the previous attempt, never paying its rewards.
    if run and not run["settled"] and run["mode"] in ("awake", "tough"):
        tx.put(user, run["mode"]+".reserved", 0)
    tx.store(user, "event", None)


def _start(tx, user, action, mode, data, catalog, char):
    pending = tx.snapshot(user, "event")
    if pending and not pending["settled"]:
        if action == pending["action"]:
            return battles.snapshot_response(pending, "battleSeq" if mode == "awake" else "m_battle_sequence")
        abandon(tx, user, pending)
    if tx.training_state(user)[0]:
        raise LookupError("finish training")
    cost = 1
    rate = 1.0
    level = battles.difficulty(tx.value(user, mode+".wins"))
    hp = 500 * level
    if mode in ("tough", "awake"):
        cost = tx.value(user, mode+".reserved") or 1
        _reserve(tx, user, mode, cost)
        rate = battles.RATES[cost]
        if mode == "tough":
            hp = tx.value(user, "tough.hp", 500)
    else:
        battles.spend(tx, user, "stamina", cost)
    name = {"awake": "覚醒", "survival": "生き残り戦", "tough": "強敵",
            "quest": "探索", "sugoroku": "すごろく"}[mode]
    seq, area = battles.build(catalog, char, name, level, hp, cost, rate)
    if mode == "awake":
        response = dict(battleSeq=seq, areaParam=area, advPartId=0, afterBattleAdvPartId=0)
    else:
        response = dict(m_battle_sequence=seq, m_area_param=area)
        if mode in ("tough", "survival"):
            response.update(m_user_data=_course(tx, user, mode), m_advPartId=0, m_afterBattleAdvPartId=0)
    tx.store(user, "event", dict(mode=mode, action=action, settled=False, char=char,
                                 skill_rates=puzzle_rules.reward_rates(tx, user, catalog),
                                 level=level, key=seq["return_key"], response=response))
    return response


def _finish(tx, user, run, damage=None, lost=False):
    mode = run["mode"]
    if run["settled"]:
        return run["clear"]
    level = run.get("level", 1)
    win = not lost
    if mode == "tough":
        hp = tx.value(user, "tough.hp", 500)
        win = not lost and damage is not None and damage >= hp
        tx.put(user, "tough.hp", 500*battles.difficulty(level) if win else hp - (damage or 0))
    if mode in ("tough", "awake"):
        tx.put(user, mode+".reserved", 0)
    if win:
        tx.add(user, mode+".wins", 1)
    money, xp = puzzle_rules.rewards(run, battles.prize(level), 9 + level) if win else (0, 0)
    status = battles.award(tx, user, money, xp)
    run.update(settled=True, won=win)
    run["clear"] = dict(status, clr_num=tx.value(user, mode+".wins"), chara_array=[], evo_item_array=[],
                        first_flag=[], stage_clr_bonus=None, survivla_get_item=[], get_money=money,
                        get_exp=xp, get_item_array=[], grace_array=[],
                        puzzle_mission_rewward=dict(exp_rate=1, money_rate=1))
    tx.store(user, "event", run)
    return run["clear"]


def clear(tx, user, payload):
    run = tx.snapshot(user, "event")
    if not run or tx.training_state(user)[0]:
        return None
    for flag, mode in (("b_survival", "survival"), ("b_sugoroku", "sugoroku")):
        if bool(payload.get(flag, 0)) != (run["mode"] == mode):
            raise LookupError("event mismatch")
    if run["mode"] == "tough" and not run["settled"]:
        raise LookupError("awaiting damage")
    return _finish(tx, user, run)


def _award_search_points(tx, user, run):
    before = tx.value(user, "search")
    tx.add(user, "search", 2)
    reward = before % 5 >= 3
    if reward:
        wallet.change(tx, user, money=50)
    run["search"] = dict(get_search_point=2, search_point_total_before=before, is_reward_get=reward,
                         reward_param=[dict(reward_name="50両", search_point=before+2)] if reward else [])
    tx.store(user, "event", run)


def handle(db, user, action, data, catalog):
    mode = _mode(action)
    for key in ("area_id", "em_sugoroku_id", "em_quest_id", "quest_id", "map_id", "survival_id",
                "tough_enemy_id", "em_tough_enemy_id", "difficulty", "em_difficulty"):
        if key in data and (type(data[key]) is not int or data[key] != 1):
            raise LookupError("unknown course")
    with database.activities.transaction(db) as tx:
        if action in ("use_bp_awake_event", "tough_enemy_useBp"):
            return _reserve(tx, user, mode, data.get("useBp", 1))
        if action == "tough_enemy_ready" or "_event_start" in action or action == "awake_event_special_start":
            char = battles.enemy(tx, user, mode, tx.value(user, mode+".wins"), catalog)
            if action == "tough_enemy_ready":
                param = catalog[char]["param"]
                level = battles.difficulty(tx.value(user, "tough.wins"))
                info = dict(m_name=param["em_name"], m_lv=level, m_modelID=param["model_id"],
                            m_attributeID=param["em_attribute"], m_hp=tx.value(user, "tough.hp", 500), m_hpMax=500*level)
                return dict(m_toughEnemyInfo=info, m_bpRates=[dict(m_point=k, m_atkRate=v)
                                                              for k, v in battles.RATES.items()])
            return _start(tx, user, action, mode, data, catalog, char)
        run = tx.snapshot(user, "event")
        if not run or run["mode"] != mode:
            if action == "awake_event_reward":
                return {}
            raise LookupError("missing event")
        damage = data.get("damage")
        if "damage" in data and (type(damage) is not int or not 0 <= damage < 2**63):
            raise ValueError("invalid damage")
        if mode == "tough" and damage is None:
            raise ValueError("missing damage")
        if action == "quest_user_update_symbol_encount":
            if damage is None:
                raise ValueError("missing damage")
            if not run["settled"]:
                run["damage"] = min(500, damage)
                tx.store(user, "event", run)
            return {}
        _finish(tx, user, run, damage, action.endswith("_lose"))
        if action == "quest_user_update_for_result":
            if not run["won"]:
                raise LookupError("lost encounter")
            if "search" not in run:
                _award_search_points(tx, user, run)
            return run["search"]
        if action == "survival_area_clear":
            money = run["clear"]["get_money"]
            return dict(m_get_reward=[dict(em_times=tx.value(user, "survival.wins"), em_stage_num=1,
                                            em_item_type=9, em_id=0, em_level=0, em_awake=0, em_num=money, em_name=f"{money}両")] if money else [])
        if action == "awake_event_special_reward":
            param = catalog[run["char"]]["param"]
            current = dict(rarity=param["rarity_id"], name=param["em_name"])
            return dict(next=False, awakeLv=tx.value(user, "awake.wins"), nowChara=current,
                        nextChara=dict(current, modelId=param["model_id"], attribute=param["em_attribute"],
                                       em_id=run["char"]))
        return {}
