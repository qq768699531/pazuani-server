"""One replayable local training area. Client-reported loot is never applied."""

import json
import random
import uuid

import battles
import puzzle_rules
import commander_state
import database.commander
import database.activities
import database.gacha
import gacha
import missions
import event_battles
import database.player
import numeric_rules
import recovery
import server_clock
import story_progress
import wallet


ACTIONS = {"mypage_area", "mypage_battle_start", "battle_return_check", "battleSeq", "useStamina", "battle_clr"}
AREA = 1
ADV_PART_ID = 0
COST = 1
NAME = "演習場"
# Local simulation only. Roll once when creating the battle sequence.
DROP_RATE = 0.30


def stage(db, user):
    with database.commander.commander_transaction(db) as tx:
        _, clears = tx.training_state(user)
    return {"stage_id": AREA, "stage_name": NAME, "get_item_id": 0, "get_item_num": 0,
            "cam_end_date": 0, "event_inf": None, "clr_flag": int(clears > 0),
            "new_flag": int(not clears), "gacha_free": 0, "icon_type": 0, "used_key_type": 0,
            "used_key_num": 0, "minute_limit": 0, "only_onceday": 0, "mode_grace": 0,
            "adv_part_id": ADV_PART_ID, **{"only_" + day: 0 for day in
                               ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")}}


def _stories(db, user, rows=None):
    if rows is None:
        rows = story_progress.parts(db, user)
    played = set(database.player.played_story_events(db, user))
    for part in story_progress.unlocked(db, user, played, rows):
        row = rows[part]
        done = story_progress.completed(row, played)
        stage_info = dict(row["stage_info"])
        area_info = dict(row["area_info"])
        if done:
            area_info.update(clr_flag=1, new_flag=0)
            if row.get("sequential"):
                stage_info.update(clr_flag=1, new_flag=0)
        yield stage_info, area_info, row


def stages(db, user, campaign, story):
    # MyPageBattle.CreateINetReqMyPageStage sets both flags for ADV_EVENT.
    if story:
        result = {}
        for info, _, _ in _stories(db, user):
            result.setdefault(info["stage_id"], info)
        return list(result.values())
    info = stage(db, user)
    if campaign:
        info.update(stage_name="探索演習", cam_end_date=2147483647)
    return [info]


def stage_story(db, payload):
    """The training stage has no story, but MyPageBattle still waits for its response."""
    part, area = payload.get("adv_part_id"), payload.get("area_id")
    if (type(part) is not int or type(area) is not int or (part, area) != (ADV_PART_ID, AREA)
            or not database.player.is_tutorial_complete(db, payload["user_id"])):
        return None
    # MyPageBattle.IsAdvPartStartEventPlay requires both IDs to be positive.
    return dict(advPartId=part, area_id=area, top_event_id=0, start_event_id=0,
                end_event_id=0, home_event_id=0)


def _settle(tx, user, rules, resources, clears, catalog, key):
    tx.clear_training(user)
    reward = tx.snapshot(user, "training.reward")
    tx.store(user, "training.reward", None)
    units = []
    if reward and reward["key"] == key and reward["drop"]:
        draws = database.gacha.GachaTransaction(tx.definition_connection())
        units.append(gacha.grant_unit(draws, user, catalog, reward["char"]))
    missions.settle(tx, user)
    level_no = battles.difficulty(clears)
    run = reward if reward and reward["key"] == key else {}
    money, xp = puzzle_rules.rewards(run, battles.prize(level_no), 9 + level_no)
    wallet.change(tx, user, money=money)
    old = commander_state.position(tx, user, rules)
    current = commander_state.award_in_transaction(tx, user, xp, rules, resources)
    policy = commander_state.recovery_rules(current.level, resources)
    state = recovery.update_in_transaction(tx, user, policy)
    if not state:
        raise LookupError("missing recovery")
    levels = []
    if current.level > old.level:
        level = {"pl_lv": current.level, "pl_nextexp": current.next_experience,
                 "pl_maxconsumption": policy.stamina_max}
        for field, key in (("pl_maxcost", "max_team_cost"), ("pl_maxfriend", "max_friends")):
            rule = rules[key]
            level[field] = min(rule["cap"], rule["base"] + rule["per_level"] * (current.level - 1))
        levels.append(level)
    return _clear_response(state, clears + 1, levels, units, money, xp)


def _clear_response(state, count, levels, units, money, xp):
    return {"clr_num": count, "lv_param": levels, "chara_array": units, "evo_item_array": [],
            "first_flag": [int(u["is_first"]) for u in units], "stage_clr_bonus": None,
            "survivla_get_item": [], "get_money": money,
            "get_exp": xp, "now_stamina": state["stamina"], "now_bp": state["bp"],
            "get_item_array": [], "grace_array": [], "puzzle_mission_rewward": {"exp_rate": 1, "money_rate": 1}}


def _story_battle(db, user, action, payload, catalog, info):
    """Test compatibility: MoveBattle follows START even for script-only stories."""
    area = info["area_id"]
    with database.activities.transaction(db) as tx:
        run = tx.snapshot(user, "story.battle")
        if run and run["area"] != area:
            run = None
        if action == "battle_clr":
            if not run or payload.get("b_survival") or payload.get("b_sugoroku"):
                raise LookupError("no matching story battle")
            tx.store(user, "story.battle", None)
            return _clear_response(battles.spend(tx, user), 1, [], [], 0, 0)
        if action == "useStamina":
            cost = payload.get("use_stamina")
            if type(cost) is not int or cost not in (-1, 0):
                raise ValueError("invalid story stamina cost")
            if not run:
                raise LookupError("story sequence missing")
            return {}

        if not run:
            enemy = battles.enemy(tx, user, "story", area, catalog)
            run = dict(area=area, char=enemy, key=uuid.uuid4().hex)
        if run["char"] not in catalog:
            raise LookupError("story enemy unavailable")
        seq, preview = battles.build(catalog, run["char"], info["area_name"], 1, 1, 0, key=run["key"])
        if action == "mypage_battle_start":
            preview.update(area_id=area, area_ryo=0)
            preview["battle_array"][0].update(stage_id=area, area_id=area)
            return {"area_param": preview}
        # Ordinary enemy type so the client confirms stamina instead of raid BP.
        seq["battle_sequence"][0]["slot_array"][0]["param"]["em_race"] = 1
        # The client reports mission counters after settlement without an area ID.
        if tx.training_state(user)[0]:
            tx.put(user, "run.story_reporting", 1)
        tx.encounter(user, run["char"])
        tx.store(user, "story.battle", run)
        return seq


def handle(db, user, action, payload, catalog):
    if action == "battle_return_check":
        with database.activities.transaction(db) as tx:
            key, _ = tx.training_state(user)
            raid = tx.snapshot(user, "raid_run")
            event = tx.snapshot(user, "event")
            requested = payload.get("return_key")
            bigboss = False
            if raid and raid["key"] == requested:
                current = tx.snapshot(raid["owner"], "raid")
                bigboss = bool(current and current["boss"]["uniqueID"] == raid["uid"]
                               and current["boss"]["hp"] and current["boss"]["escapeTime"] > server_clock.unix_seconds())
            story = tx.snapshot(user, "story.battle")
            battle = bool(key and key == requested or story and story["key"] == requested
                          or event and not event["settled"] and event["key"] == requested)
            return {"battle": battle, "bigboss": bigboss}
    if not database.player.is_tutorial_complete(db, user):
        raise LookupError("training locked")
    if action == "mypage_area":
        if payload.get("cam_mode") is True and type(payload.get("stage_id")) is int:
            rows = story_progress.parts(db, user)
            areas = [area for stage_info, area, _ in _stories(db, user, rows)
                     if stage_info["stage_id"] == payload["stage_id"]]
            if areas or any(row["stage_info"]["stage_id"] == payload["stage_id"] for row in rows.values()):
                return {"bSDCampaign": False, "area_array": areas}
        if payload.get("stage_id") != AREA or type(payload.get("cam_mode")) is not bool:
            return {"bSDCampaign": False, "area_array": []}
        info = stage(db, user)
        return {"bSDCampaign": False, "area_array": [{"area_id": AREA, "area_name": NAME,
                "area_consumption": COST, "clr_flag": info["clr_flag"], "new_flag": info["new_flag"],
                "gacha_free": 0, "num_battle": 1}]}
    if action == "battle_clr":
        raw = payload.get("btlclr_json")
        if not isinstance(raw, str):
            raise ValueError("missing battle result")
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError("invalid training result")
        area = result.get("area_id")
    else:
        area = payload.get("area_id")
    # The clear request supplies area_id inside btlclr_json without cam_mode.
    if type(area) is int and (payload.get("cam_mode") is True or action == "battle_clr" and area != AREA):
        rows = story_progress.parts(db, user)
        for _, info, row in _stories(db, user, rows):
            if info["area_id"] == area:
                if row.get("sequential"):
                    return _story_battle(db, user, action, payload, catalog, info)
                if action == "mypage_battle_start" and row.get("area_param"):
                    return {"area_param": row["area_param"]}
                # A sequence alone cannot establish stamina and settlement rules.
                raise LookupError("story battle unavailable")
        if any(row["area_info"]["area_id"] == area for row in rows.values()):
            raise LookupError("story area locked")
    if type(area) is not int or area != AREA or type(payload.get("cam_mode", False)) is not bool:
        raise ValueError("invalid training area")
    with database.activities.transaction(db) as tx:
        key, clears = tx.training_state(user)
        difficulty = battles.difficulty(clears)
        if action == "mypage_battle_start":
            enemy = battles.enemy(tx, user, "training", clears, catalog)
            _, preview = battles.build(catalog, enemy, NAME, difficulty, 100*difficulty, COST)
            pending = tx.snapshot(user, "training.reward")
            rates = (pending.get("skill_rates", {}) if pending and pending["key"] == key
                     else puzzle_rules.reward_rates(tx, user, catalog))
            preview["area_bossgetrate"] = puzzle_rules.boss_chance(rates, DROP_RATE)
            return {"area_param": preview}
        definitions = tx.definition_connection()
        rules = numeric_rules.load_commander_progression(definitions)
        resources = numeric_rules.load_recovery_rules(definitions)
        if action == "battle_clr":
            event = event_battles.clear(tx, user, payload)
            if event is not None:
                return event
            if payload.get("b_survival", 0) or payload.get("b_sugoroku", 0):
                raise ValueError("wrong training mode")
            return _settle(tx, user, rules, resources, clears, catalog, key)
        if action == "useStamina":
            # v63000 sends -1 for ordinary battles. Test compatibility:
            # charge the configured COST once per run below.
            requested_cost = payload.get("use_stamina")
            if type(requested_cost) is not int or requested_cost not in (-1, COST):
                raise ValueError("invalid stamina cost")
        if tx.value(user, "run.story_reporting"):
            tx.put(user, "run.story_reporting", 0)
        if not key:
            event = tx.snapshot(user, "event")
            event_battles.abandon(tx, user, event)
            level = commander_state.position(tx, user, rules).level
            policy = commander_state.recovery_rules(level, resources)
            if not recovery.update_in_transaction(tx, user, policy, resource="stamina", amount=COST):
                raise LookupError("missing stamina")
            key = uuid.uuid4().hex
            tx.start_training(user, key)
        if action == "useStamina":
            return {}
        enemy = battles.enemy(tx, user, "training", clears, catalog)
        reward = tx.snapshot(user, "training.reward")
        if not reward or reward["key"] != key:
            rates = puzzle_rules.reward_rates(tx, user, catalog)
            chance = puzzle_rules.boss_chance(rates, DROP_RATE)
            reward = dict(key=key, char=enemy, skill_rates=rates,
                          drop=random.random() < chance)
            tx.store(user, "training.reward", reward)
        tx.encounter(user, enemy)
        sequence, _ = battles.build(catalog, enemy, NAME, difficulty, 100*difficulty, COST, key=key)
        # Test compatibility: v63000 treats a lone final enemy with
        # em_race != 1 as a raid and waits for useBp instead of useStamina.
        sequence["battle_sequence"][0]["slot_array"][0]["param"]["em_race"] = 1
        sequence["boss_get_info"].update(get_flag=reward["drop"], boss_param=catalog[enemy]["param"])
        return sequence
