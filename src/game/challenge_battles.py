"""v63000 strong-enemy and survival encounters."""
# 强敌选档与扣斗志分两次请求。GamePuzzle 第 3498 行才发扣费请求。
# 重发只能刷新恢复倒计时。生存战按场次累计，逐关展示和最终发放分开。
# [资料来源](../../docs/SOURCES.md#活动与协战)

from contextlib import nullcontext

from database import core
from database.activities import Activities
import database.gift_store
from game import battles, counters, friends, gacha, gifts, normal_battles, puzzle_rules, raids, server_clock, wallet
from game.domain.formation import FORMATION_SLOTS


ACTIONS = frozenset("""
tough_enemy tough_enemy_ready tough_enemy_event_start tough_enemy_useBp tough_enemy_user_update
survival survival_stage survival_reward survival_event_start survival_area_clear survival_user_update
unlock_keybattle boss_get_persuasion
""".split())

# [活动与协战](../../docs/SOURCES.md#活动与协战)：前三档按原包量级拟定，超級取录像，幻玉沿用 2024 年记录。
TOUGH = {
    1: ("初級", 10**4, 200),
    2: ("中級", 10**8, 1000),
    3: ("上級", 10**12, 8000),
    4: ("超級", 10**16, 16000),
}
TOUGH_AREAS = battles.TOUGH_AREAS
SURVIVAL = battles.SURVIVAL_ENEMIES
SURVIVAL_COST = 3
# [2025-09-16 强敌战](../../docs/SOURCES.md#活动与协战)，资源 ID 与图鉴编号不同。
TARGET = 100138
RUN_SECONDS = 24 * 60 * 60


def recoverable(tx, user, slot, run):
    if server_clock.unix_seconds() >= run["expires"]:
        return False
    # Survival consumes the entry item at start, before issuing the sequence.
    if slot == "survival.battle":
        return not run["settled"]
    return battles.resumable(tx, user, run)


def _run(tx, user, slot):
    run = tx.snapshot(user, slot)
    if run and not run["settled"] and not recoverable(tx, user, slot, run):
        return None
    return run


def available(catalog):
    return {TARGET, *SURVIVAL.values()}.issubset(gacha.pool_ids(catalog))


def _match(data, **expected):
    for key, value in expected.items():
        if type(data.get(key)) is not type(value) or data[key] != value:
            raise LookupError("challenge request mismatch")


def _helper(tx, user, data):
    helper = data.get("help_user_id")
    if (type(helper) is not int or not -1 <= helper < 2**31
            or helper > 0 and not friends.is_helper(tx, user, tx.registered_account(helper))):
        raise LookupError("challenge helper unavailable")
    return helper


def _sequence(tx, user, catalog, char, name, area_id, level, hp, cost, rate, course, *, support,
              skill_rates=None, hp_now=None):
    if skill_rates is None:
        skill_rates = friends.battle_rates(tx, user, catalog, support)
    seq, area = battles.build(catalog, char, name, level, hp, cost, rate, hp_now=hp_now)
    seq["battle_sequence"][0]["slot_array"][0]["param"]["em_race"] = 1
    area.update(area_id=area_id, area_ryo=0)
    area["battle_array"][0].update(area_id=area_id)
    tx.encounter(user, char)
    response = dict(m_battle_sequence=seq, m_area_param=area, m_user_data=course,
                    m_advPartId=0, m_afterBattleAdvPartId=0)
    return dict(area=area_id, key=seq["return_key"], response=response, support=support,
                skill_rates=skill_rates, settled=False)


def _tough_state(tx, user, difficulty):
    _, maximum, _ = TOUGH[difficulty]
    # ToughEnemyUserCourseData.m_now_hp 是 long，活动计数仅支持 32 位。只保存未击破的剩余血量。
    hp = tx.snapshot(user, f"tough.hp.{difficulty}")
    if hp is not None and (type(hp) is not int or not 0 < hp <= maximum):
        raise ValueError("invalid strong enemy health")
    return dict(m_difficulty=difficulty - 1, m_now_hp=maximum if hp is None else hp,
                m_kill_cnt=tx.value(user, f"tough.wins.{difficulty}"))


def _tough_top(tx, user):
    rows = []
    for difficulty, (name, _, medals) in TOUGH.items():
        wins = _tough_state(tx, user, difficulty)["m_kill_cnt"]
        reward = dict(em_killcnt=wins+1, em_item_type=3, em_id=19, em_level=0,
                      em_awake=0, em_num=medals, em_name="強敵幻玉")
        rows.append(dict(em_difficulty=difficulty - 1, em_area_id=TOUGH_AREAS[difficulty],
                         em_reward_id=difficulty, damage_rate=0.0, defeat_add=float(medals),
                         reward_data=[reward], area_name=name))
    return dict(tough_enemy_id=1, tough_enemy_text="強敵戦", data_num=len(rows),
                tough_enemy_data=rows, advPartId=0, advPartPlayFlag=0)


def _clear_response(status, count, money, xp, earned):
    return dict(status, clr_num=count, chara_array=[], evo_item_array=[], first_flag=[], stage_clr_bonus=None,
                survivla_get_item=earned, get_money=money, get_exp=xp, get_item_array=[], grace_array=[],
                puzzle_mission_rewward=dict(exp_rate=1, money_rate=1))


def tough_clear(tx, user, data, area):
    # MyPageDirector reports the damage before MyPageResult requests the
    # ordinary result layout. The killing blow has already paid everything.
    _match(data, b_survival=0, b_sugoroku=0)
    run = tx.snapshot(user, "tough.battle")
    if not run or run["area"] != area or "clear" not in run:
        raise LookupError("missing strong enemy victory")
    return run["clear"]


def _tough(tx, user, action, data, catalog):
    if action == "tough_enemy":
        return _tough_top(tx, user)
    run = _run(tx, user, "tough.battle")
    if action == "tough_enemy_useBp":
        if not run or run["settled"]:
            raise LookupError("no strong enemy")
        _match(data, useBp=run["cost"])
        if not run["paid"]:
            state = battles.spend(tx, user, "bp", run["cost"])
            tx.store(user, "tough.battle", dict(run, paid=True))
        else:
            state = battles.spend(tx, user)
        # INetReqToughEnemyUseBp.callback reads the time to full at 0x6C4254.
        return {"m_bp_rec_all": state["bp_full"]}
    start = action == "tough_enemy_event_start"
    prefix = "em_" if start else ""
    # 6.3.0 CButtonDifficulty.init (0x6A0674) labels 0 as 初級 and
    # 1 as 中級. The configured enemy level and reward tier start at 1.
    index = data.get(prefix + "difficulty")
    if type(index) is not int or index + 1 not in TOUGH:
        raise LookupError("unknown difficulty")
    difficulty = index + 1
    _match(data, **{prefix + "tough_enemy_id": 1})
    name, maximum, medals = TOUGH[difficulty]
    area = TOUGH_AREAS[difficulty]
    state = _tough_state(tx, user, difficulty)
    hp = state["m_now_hp"]
    if action == "tough_enemy_user_update":
        damage = data.get("damage")
        if (not run or not run["paid"] or run["area"] != area or type(damage) is not int
                or not 0 <= damage < 2**63):
            raise LookupError("no matching paid challenge")
        if run["settled"]:
            _match(data, damage=run["damage"])
            return None
        if damage >= hp:
            count = counters.add(tx, user, f"tough.wins.{difficulty}", 1)
            # 按开战时队伍和助战的最高宝刀档位结算，忽略客户端自报倍率。
            bonus = run["skill_rates"].get("tough_medal", 10000)
            raids.give_medals(tx, user, "tough_medal", medals * bonus // 10000)
            money, xp = puzzle_rules.rewards(run, battles.prize(difficulty), 9+difficulty)
            status = battles.award(tx, user, money, xp)
            run["clear"] = _clear_response(status, count, money, xp, [])
            tx.store(user, "battle.mission", dict(key=run["key"], area=area))
            friends.record_support(tx, user, run["support"])
        tx.store(user, f"tough.hp.{difficulty}", None if damage >= hp else hp - damage)
        tx.store(user, "tough.battle", dict(run, settled=True, damage=damage))
        return None
    _match(data, area_id=area)
    if action == "tough_enemy_ready":
        param = catalog[TARGET]["param"]
        info = dict(m_name=param["em_name"], m_modelID=param["model_id"], m_attributeID=param["em_attribute"],
                    m_lv=difficulty, m_hp=hp, m_hpMax=maximum)
        return dict(m_toughEnemyInfo=info, m_bpRates=[dict(m_point=k, m_atkRate=v) for k, v in battles.RATES.items()])
    _match(data, cam_mode=True)
    rate = data.get("attack_rate")
    cost = next((k for k, v in battles.RATES.items() if type(rate) in (float, int) and rate == v), None)
    helper = _helper(tx, user, data)
    if not cost:
        raise LookupError("unknown strong-enemy multiplier")
    if run and not run["settled"]:
        # GamePuzzle confirms BP separately. A new selection can supersede
        # an abandoned start until that confirmation binds the encounter.
        if (run["area"], run["cost"], run["helper"]) == (area, cost, helper):
            return battles.snapshot_response(run, "m_battle_sequence")
        if run["paid"]:
            raise LookupError("finish the paid challenge first")
    if battles.spend(tx, user)["bp"] < cost:
        raise LookupError("insufficient BP")
    course = dict(m_tough_enemy_id=1, m_course_data=[_tough_state(tx, user, d) for d in TOUGH])
    run = _sequence(tx, user, catalog, TARGET, name, area, difficulty, maximum, cost, rate, course,
                    support=friends.support_offer(tx, user, helper), hp_now=hp)
    if difficulty == 4:
        # 录像只见首轮数字 6，攻击后的间隔仍由 em_cnt 决定。
        slot, = run["response"]["m_battle_sequence"]["battle_sequence"][0]["slot_array"]
        slot["em_startcnt"] = 6
    tx.store(user, "battle.mission", None)
    tx.store(user, "tough.battle", dict(run, paid=False, cost=cost, helper=helper, lineup=battles.lineup(tx, user),
                                       expires=server_clock.unix_seconds()+RUN_SECONDS))
    return run["response"]


def public_survival_rewards(db):
    with core.read(db) as conn:
        return survival_rewards(conn, 0)


def survival_rewards(reader, times):
    items = database.gift_store.items(reader)
    if any(key not in items or items[key][0] != key for key in (25, 5)):
        raise LookupError("missing survival reward")
    rows = []
    for index in range(len(SURVIVAL)):
        money = battles.prize(index + 1)
        rows.append(dict(em_times=times, em_stage_num=index+1, em_item_type=3, em_id=9,
                         em_level=0, em_awake=0, em_num=money, em_name=f"{money}両"))
    for key in (25, 5):
        rows.append(dict(rows[-1], em_id=key, em_num=1, em_name=items[key][1]))
    return rows


def _survival_view(tx, action, times):
    stages = dict(em_difficulty=1, em_stage_num=len(SURVIVAL), em_stage_no=list(SURVIVAL))
    rewards = dict(em_id=1, em_data=survival_rewards(tx, times))
    if action == "survival_stage":
        return stages
    if action == "survival_reward":
        return rewards
    row = dict(em_difficulty=1, em_need_morale=SURVIVAL_COST, em_reward_id=1, em_stage_num=len(SURVIVAL),
               em_property="炎・氷・嵐", stage_data=stages["em_stage_no"], reward_data=rewards["em_data"],
               area_name="生き残り戦")
    return dict(survival_id=1, survival_text="生き残り戦", data_num=1, survival_data=[row],
                advPartId=0, advPartPlayFlag=0)


def _survival_money(run):
    return sum(item["m_num"] for item in run["earned"]
               if item["m_item_type"] == 3 and item["m_item_id"] == 9)


def settle_expired_survival(tx, user, now):
    # The home transaction already owns the player's save lock. A missing
    # run must not lock the gap where a different player could insert one.
    reader = tx.read_only()
    slot = "survival.battle"
    fields = reader.snapshot_fields(user, slot, ("settled", "expires"))
    if fields and fields["settled"] == "0" and now >= int(fields["expires"]):
        run = reader.snapshot(user, slot)
        wallet.change(tx, user, money=_survival_money(run))
        tx.store(user, slot, None)


def _survival_start(tx, user, data, catalog, times):
    area = data.get("area_id")
    if type(area) is not int or area not in SURVIVAL:
        raise LookupError("unknown survival area")
    index = list(SURVIVAL).index(area)
    _match(data, cam_mode=True, del_item=int(index == 0), last_area=int(index == len(SURVIVAL)-1))
    # Keep the expired record until a replacement commits. User policy pays
    # completed checkpoints on abandonment, but never counts a course win.
    run = tx.snapshot(user, "survival.battle")
    active = run and not run["settled"] and server_clock.unix_seconds() < run["expires"]
    if active and run["area"] == area and (index or not run.get("reward")):
        _match(data, help_user_id=run["helper"])
        return battles.snapshot_response(run, "m_battle_sequence")
    if index:
        if not active or run["index"]+1 != index or not run.get("reward"):
            raise LookupError("previous survival area not finished")
        helper = run["helper"]
        _match(data, help_user_id=helper)
        expires, support, earned = run["expires"], run["support"], run["earned"]
        cost = 0
    else:
        helper = _helper(tx, user, data)
        cost = SURVIVAL_COST
        battles.spend(tx, user, "stamina", cost)
        if run and not run["settled"]:
            wallet.change(tx, user, money=_survival_money(run))
        expires = server_clock.unix_seconds()+RUN_SECONDS
        support = friends.support_offer(tx, user, helper)
        earned = []
    course = dict(m_survival_id=1, m_course_data=[dict(m_difficulty=1, m_times=times, m_stage_num=index)])
    char = SURVIVAL[area]
    # GameDirector continues with the same helper and entry debit. The
    # lender can change formation while this player is still in the course.
    current = _sequence(tx, user, catalog, char, catalog[char]["param"]["em_name"], area,
                        index+1, 100*(index+1), cost, 1.0, course, support=support,
                        skill_rates=run["skill_rates"] if index else None)
    tx.store(user, "survival.battle", dict(current, helper=helper, index=index, times=times,
                                          expires=expires, earned=earned))
    return current["response"]


def _survival(tx, user, action, data, catalog):
    times = tx.value(user, "survival.wins")
    if action in ("survival", "survival_stage", "survival_reward"):
        return _survival_view(tx, action, times)
    if action == "survival_event_start":
        return _survival_start(tx, user, data, catalog, times)
    run = _run(tx, user, "survival.battle")
    if not run:
        raise LookupError("missing survival sequence")
    _match(data, survival_id=1, difficulty=1)
    if action == "survival_user_update":
        if not run["settled"]:
            raise LookupError("missing survival clear")
        # MyPageResult 0x5F1820–0x5F1840 resets the stage only on the last area.
        _match(data, times=times, stage_num=(run["index"]+1) % len(SURVIVAL))
        return None
    _match(data, cam_mode=True, area_index=run["index"], reward_id=1)
    if run.get("reward"):
        return run["reward"]
    grants = [r for r in survival_rewards(tx, times) if r["em_stage_num"] == run["index"]+1]
    for grant in grants:
        item = grant["em_id"]
        if item != 9:
            gifts.grant_item(tx, user, item, grant["em_num"])
        # MyPageResult.updateItem adds one to m_area_reward to display the area number.
        run["earned"].append(dict(m_item_type=grant["em_item_type"], m_item_id=item,
                                  m_num=grant["em_num"], m_name=grant["em_name"],
                                  m_level=grant["em_level"], m_awake=grant["em_awake"],
                                  m_area_reward=run["index"]))
    response = dict(m_get_reward=grants)
    tx.store(user, "survival.battle", dict(run, reward=response))
    return response


def survival_stamina(reader, user, data):
    # The client sends SurvivalData.em_need_morale, even though the entry
    # transaction already spent it. Never charge a confirmation or retry.
    _match(data, area_id=-1, cam_mode=True, use_stamina=SURVIVAL_COST)
    run = _run(reader, user, "survival.battle")
    if not run or run["settled"]:
        raise LookupError("no active survival battle")


# CGameSurvivalContinue 在选择退出前已收取本关奖励 (0x53F490)。
# 主动退出仍走 battle_clr，MyPageResult 到末关才加周数 (0x5F1820)。
def survival_battle(tx, user, data, area):
    if not tx.save_exists(user):
        raise LookupError("missing save")
    run = _run(tx, user, "survival.battle")
    # GameDirector keeps the entry area in GlobalWork.m_areaId across
    # waves (0x78EDB0, 0x78F490). Only the saved run identifies progress.
    if not run or area != next(iter(SURVIVAL)):
        raise LookupError("no matching survival battle")
    _match(data, b_survival=1, b_sugoroku=0)
    if not run.get("reward"):
        raise LookupError("survival area incomplete")
    if run["settled"]:
        return run["clear"]
    # GamePuzzle 0x5203D4 sends ESCAPE to CLEAR_END after an area reward.
    # Keep earned items but reserve course credit and XP for the final area.
    count, xp = run["times"], 0
    if run["index"] == len(SURVIVAL)-1:
        count = counters.add(tx, user, "survival.wins", 1)
        _, xp = puzzle_rules.rewards(run, 0, 10)
    # MyPageResult refreshes the balance before battle_clr and animates
    # these items separately from get_money. Pay the recorded amounts once.
    status = battles.award(tx, user, _survival_money(run), xp)
    friends.record_support(tx, user, run["support"])
    result = _clear_response(status, count, 0, xp, run["earned"])
    tx.store(user, "survival.battle", dict(run, settled=True, clear=result))
    tx.store(user, "battle.mission", dict(key=run["key"], area=run["area"]))
    return result


def handle(db, user, action, data, catalog):
    start = action in ("tough_enemy_event_start", "survival_event_start")
    # Two independent players can hit the same empty run or kill-counter
    # range. Unpaid BP confirmation also rechecks the formation under lock.
    # Each survival checkpoint reads item definitions and rewrites the run.
    # Serialize before locking either to avoid cross-player next-key deadlocks.
    write = start or action in ("tough_enemy_useBp", "tough_enemy_user_update", "survival_area_clear")
    gate = battles.write_gate if write else nullcontext()
    with gate, core.transaction(db, Activities) as tx:
        if start:
            friends.lock_participants(tx, user, data.get("help_user_id"))
        state = tx.tutorial_state(user)
        if not state or not state[1] or not tx.party_members(user, FORMATION_SLOTS):
            raise LookupError("challenge unavailable")
        if action == "unlock_keybattle":
            return normal_battles.unlock(tx, user, data, catalog)
        if action == "boss_get_persuasion":
            return normal_battles.persuade(tx, user, data, catalog)
        if action not in ACTIONS or not available(catalog):
            raise LookupError("unknown challenge request")
        if action.startswith("tough_enemy"):
            return _tough(tx, user, action, data, catalog)
        return _survival(tx, user, action, data, catalog)
