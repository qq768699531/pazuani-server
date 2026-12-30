"""Stage selection, battle lifecycle and story mode."""
# 普通战先锁定开战数据，再按该场次扣费与结算。断线恢复时沿用已生成的阵容和掉落。
# [资料来源](../../docs/SOURCES.md#战斗与结算)

from game import tutorial as tutorial_rules
import logging
import uuid
from contextlib import nullcontext

from database import core
from database.activities import Activities
from game import player
from database.core import connect
from game import (
    battle_drops, battles, cat_battles, challenge_battles, character_definitions, event_battles,
    friends, gacha, grace_battles, normal_battles, puzzle_rules, server_clock, stage_rewards,
    story_progress, tutorial_catalog, weekday_battles,
)


ACTIONS = {"mypage_area", "mypage_battle_start", "battle_return_check", "battleSeq", "useStamina", "battle_clr"}


def start_tutorial_battle(db, user_id, catalog):
    # Replay also requests the sequence. The preview team lives on the client.
    character_id = player.supported_character(db, user_id)
    if character_id is None:
        return None
    character = character_definitions.stock_character(catalog, character_id, db=db)
    candidates = sorted(key for key in gacha.pool_ids(catalog) if key != character_id)
    if not candidates:
        raise LookupError("tutorial enemy definition unavailable")
    selection = player.starter_selection(db, user_id)
    if selection is None:
        raise LookupError("tutorial selection unavailable")
    data = tutorial_catalog.first_battle(character, selection, candidates, catalog)
    with core.transaction(db, Activities) as tx:
        state = tx.tutorial_state(user_id)
        if not state:
            return None
        run = tx.snapshot(user_id, "tutorial.battle")
        if not run or run["replay"] != bool(state[1]) or (state[1] and run["settled"]):
            run = dict(key=uuid.uuid4().hex, area=data["areaParam"]["area_id"],
                       replay=bool(state[1]), settled=False)
            tx.store(user_id, "tutorial.battle", run)
        data["battleSeq"]["return_key"] = run["key"]
    return data


def _stories(db, user, rows=None):
    if rows is None:
        rows = story_progress.parts(db)
    played = set(player.played_story_events(db, user))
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


def story(db, user, part, area, catalog, tutorials):
    data = story_progress.lookup(db, user, part, area)
    if data is None and part == 0 and area > 0:
        battle = normal_battles.no_story(db, user, catalog, area)
        if battle is None:
            raise story_progress.StoryLocked("ordinary battle unassigned")
        return battle
    if data is None:
        selection = player.starter_selection(db, user)
        if selection is None:
            raise LookupError("persisted tutorial starter selection unavailable")
        data = tutorial_catalog.story(tutorials, selection, part, area)
    if not any(data[field] > 0 for field in story_progress.EVENTS):
        raise story_progress.StoryLocked("no assigned event")
    return data


def stage_menu(db, user, campaign, story, catalog):
    if not player.is_tutorial_complete(db, user):
        return [], None, None
    stages = _stages(db, user, campaign, story, catalog)
    if story and not stages:
        logging.warning("No unlocked story stages. Check schedule and prerequisites.")
    if not campaign or story:
        return stages, None, None
    survival = challenge_battles.survival_info() if challenge_battles.available(catalog) else None
    return stages, survival, grace_battles.info(stages)


def _stages(db, user, campaign, story, catalog):
    # MyPageBattle.CreateINetReqMyPageStage sets both flags for ADV_EVENT.
    if story and campaign:
        result = {}
        for info, _, _ in _stories(db, user):
            result.setdefault(info["stage_id"], info)
        return list(result.values())
    if campaign:
        with core.transaction(db, Activities) as tx:
            result = normal_battles.campaign(tx, user, catalog)
            try:
                rows = grace_battles.rows(catalog)
            except LookupError:
                if not result and not challenge_battles.available(catalog):
                    raise LookupError("missing battle schedule")
                return result
            stage, = normal_battles.listing(tx, user, rows)
            # MyPageBattle.StageInit renders the first entry as the grace banner.
            # A later non-zero mode still activates the banner but opens row zero.
            stage.update(mode_grace=1, cam_end_date=server_clock.week_end())
            return [stage, *result, grace_battles.flower_stage(tx, user, catalog)]
    if story:
        raise LookupError("missing battle schedule")
    rows = normal_battles.schedule(db, user, catalog)
    with core.transaction(db, Activities) as tx:
        return normal_battles.listing(tx, user, rows, catalog=catalog)


def _clear_response(state, count, levels, units, money, xp, materials=None):
    return {"clr_num": count, "lv_param": levels, "chara_array": units, "evo_item_array": materials or [],
            "first_flag": [int(u["is_first"]) for u in units], "stage_clr_bonus": None,
            "survivla_get_item": [], "get_money": money,
            "get_exp": xp, "now_stamina": state["stamina"], "now_bp": state["bp"],
            "get_item_array": [], "grace_array": [], "puzzle_mission_rewward": {"exp_rate": 1, "money_rate": 1}}


def _helper(tx, user, payload, run):
    helper = payload.get("help_user_id")
    if type(helper) is not int or not -(2**31) <= helper < 2**31:
        raise ValueError("invalid helper ID")
    if run and run["helper"] != helper:
        raise LookupError("helper changed during battle")
    if not run and helper > 0 and not friends.is_helper(tx, user, tx.registered_account(helper)):
        raise LookupError("helper unavailable")
    return helper


def _ordinary_battle(db, user, action, payload, catalog, area):
    gate = battles.write_gate if action in ("battleSeq", "useStamina", "battle_clr") else nullcontext()
    with gate, core.transaction(db, Activities) as tx:
        friends.lock_participants(tx, user, payload.get("help_user_id") if action == "battleSeq" else None)
        # A replay and an ordinary area may both use area_id=1. useStamina
        # carries no return key, so the last requested sequence selects the mode.
        if action in ("battleSeq", "useStamina"):
            replay = tx.snapshot(user, "tutorial.battle")
            if replay and replay["replay"] and not replay["settled"]:
                if action == "battleSeq":
                    tx.store(user, "tutorial.battle", None)
                elif replay["area"] == area:
                    return _confirm_tutorial(tx, user, replay, payload)
        paid = tx.snapshot(user, "normal.battle")
        road = area in grace_battles.AREAS
        if (road or area in cat_battles.AREAS) and action != "battle_clr" and not payload["cam_mode"]:
            raise LookupError("campaign required")
        if area in weekday_battles.AREAS and action != "battle_clr":
            if not payload["cam_mode"] or (
                    not (paid and paid["area"] == area) and area // 100 != weekday_battles.today()[0]):
                raise LookupError("closed weekday battle")
        if area in normal_battles.KEY_AREAS and action != "battle_clr" and not payload["cam_mode"]:
            raise LookupError("key campaign required")
        if action == "battle_clr":
            if not paid:
                return _replay_clear(tx, user, area, payload, ordinary=True)
            if paid["area"] != area:
                raise LookupError("no paid battle")
            money, xp = puzzle_rules.rewards(paid, paid["money"], paid["exp"])
            units, materials = battle_drops.grant(tx, user, paid["sequence"], catalog, apply_settings=not road)
            award = battles.award(tx, user, money, xp)
            friends.record_support(tx, user, paid["support"])
            count = tx.add(user, f"battle.clear.{area}", 1)
            if area in weekday_battles.AREAS:
                weekday_battles.record_clear(tx, user)
            tx.store(user, "battle.capture", paid["capture"])
            tx.store(user, "normal.battle", None)
            result = _clear_response(dict(stamina=award["now_stamina"], bp=award["now_bp"]),
                                     count, award["lv_param"], units, money, xp, materials)
            if road:
                result["grace_array"] = grace_battles.settle(tx, user, paid, units)
            if count == 1 and "first_clear_item" in paid:
                result["stage_clr_bonus"] = stage_rewards.grant(tx, user, paid["first_clear_item"])
            _remember_clear(tx, user, paid, payload, result, ordinary=True)
            return result
        # A different area's pending sequence must not evict a paid encounter.
        # The client stores one battle save. Replace it only after a new debit.
        active = paid is not None and paid["area"] == area
        run = paid if active else tx.snapshot(user, "normal.ready")
        if not active and run and (
                "ends" in run and run["ends"] <= server_clock.unix_seconds()
                or run["lineup"] != battles.lineup(tx, user)):
            run = None
        if action == "useStamina":
            if not run or run["area"] != area:
                raise LookupError("no battle sequence")
            cost = payload.get("use_stamina")
            if type(cost) is not int or cost not in (-1, run["cost"]):
                raise ValueError("invalid stamina cost")
            if not active:
                battle_drops.check_capacity(tx, user, run["sequence"], catalog)
                battles.spend(tx, user, "stamina", run["cost"])
                battle_drops.debit(tx, user, area)
                tx.store(user, "normal.battle", run)
                tx.store(user, "normal.ready", None)
                tx.store(user, "battle.mission", None)
            return None
        if run and run["area"] == area:
            if action == "mypage_battle_start":
                return {"area_param": run["preview"]}
            _helper(tx, user, payload, run)
            tx.store(user, "battle.mission", None)
            return run["sequence"]
        ordinary = False
        if area == grace_battles.FLOWER_AREA:
            row = grace_battles.flower_battle(tx, user, catalog)
        elif road:
            row = grace_battles.rows(catalog)[area]
        elif area in cat_battles.AREAS:
            row = cat_battles.rows(catalog)[area]
        elif area in weekday_battles.AREAS:
            row = normal_battles.weekday_rows(tx, area // 100, catalog)[area]
        elif area in normal_battles.KEY_AREAS:
            row = normal_battles.key_rows(tx, user, catalog, normal_battles.KEY_AREAS[area], area=area)[area]
        else:
            ordinary = True
            reader = tx.connection.reader()
            row = normal_battles.schedule(db, user, catalog, reader=reader).get(area)
        if row is None:
            raise LookupError("unknown ordinary battle area")
        if row.get("locked") or any(not tx.value(user, f"battle.clear.{key}") for key in row["requires"]):
            raise LookupError("locked area")
        # MyPageBattle previews the area before selecting an ally. Only the
        # battle sequence carries help_user_id. Freeze that leader's skills now.
        ally_skills = ()
        if action == "battleSeq":
            helper = _helper(tx, user, payload, None)
            support = friends.support_offer(tx, user, helper)
            ally_skills = friends.helper_skills(tx, (support or {}).get("account"), catalog)
        rates = puzzle_rules.reward_rates(tx, user, catalog, ally_skills=ally_skills)
        row, rates = normal_battles.apply_bonus(row, rates)
        row = battle_drops.apply_rates(row, rates)
        preview = normal_battles.preview(row)
        offer = normal_battles.capture_offer(tx, user, row, catalog, rates)
        if offer:
            preview.update(area_bossgetrate=offer["chance"], gacha_free=offer["free"])
        if action == "mypage_battle_start":
            # A new preview must be representable by GameCockpit's DropInfo icons.
            battle_drops.validate_materials(tx, [row])
            return {"area_param": preview}
        lineup = battles.lineup(tx, user)
        if not lineup or lineup[0][0] != 0 or battles.spend(tx, user)["stamina"] < row["area_consumption"]:
            raise LookupError("missing team or stamina")
        key = uuid.uuid4().hex
        seq = normal_battles.sequence(row, catalog, key, ordinary=ordinary)
        battle_drops.prepare(tx, user, row, seq, catalog)
        if ordinary:
            battle_drops.add_raid_ticket(seq)
        capture = normal_battles.capture(tx, user, row, catalog, offer, seq)
        run = dict(area=area, key=key, helper=helper, sequence=seq, preview=preview,
                   support=support,
                   cost=row["area_consumption"], money=row["money"], exp=row["exp"],
                   lineup=lineup, skill_rates=rates, capture=capture)
        if "first_clear_item" in row:
            run["first_clear_item"] = row["first_clear_item"]
        if (area in weekday_battles.AREAS or area == grace_battles.FLOWER_AREA
                or area in normal_battles.KEY_AREAS or area in cat_battles.AREAS):
            run["ends"] = row["ends"]
        for wave in seq["battle_sequence"]:
            for unit in wave["slot_array"]:
                tx.encounter(user, unit["chara_id"])
        tx.store(user, "normal.ready", run)
        tx.store(user, "battle.mission", None)
        return seq


def _remember_clear(tx, user, run, payload, result, *, ordinary):
    receipt = dict(key=run["key"], area=run["area"], ordinary=ordinary)
    request = payload["clear_request"]
    if request:
        receipt.update(clear_request=request, clear_result=result)
    tx.store(user, "battle.mission", receipt)


def _replay_clear(tx, user, area, payload, *, ordinary):
    # NetworkManager.retryNetRequest can resend BattleClr after commit.
    # Never consume another drop or overwrite the subsequent mission report.
    request = payload["clear_request"]
    receipt = tx.snapshot(user, "battle.mission")
    if (request and receipt and receipt["area"] == area and receipt.get("ordinary") is ordinary
            and receipt.get("clear_request") == request):
        return receipt["clear_result"]
    raise LookupError("no matching battle settlement")


def _story_battle(db, user, action, payload, catalog, info):
    """MoveBattle follows START even for script-only stories."""
    area = info["area_id"]
    # A story preview also writes the selected enemy for the later sequence.
    gate = nullcontext() if action == "useStamina" else battles.write_gate
    with gate, core.transaction(db, Activities) as tx:
        if not tx.save_exists(user):
            raise LookupError("save unavailable")
        run = tx.snapshot(user, "story.battle")
        if run and run["area"] != area:
            run = None
        if action == "battle_clr":
            if payload.get("b_survival") or payload.get("b_sugoroku"):
                raise LookupError("invalid story battle mode")
            if not run:
                return _replay_clear(tx, user, area, payload, ordinary=False)
            result = _clear_response(battles.spend(tx, user), 1, [], [], 0, 0)
            tx.store(user, "story.battle", None)
            _remember_clear(tx, user, run, payload, result, ordinary=False)
            return result
        if action == "useStamina":
            cost = payload.get("use_stamina")
            if type(cost) is not int or cost not in (-1, 0):
                raise ValueError("invalid story stamina cost")
            if not run:
                raise LookupError("story sequence missing")
            return {}

        if action == "battleSeq":
            helper = _helper(tx, user, payload, run)
            if run:
                tx.store(user, "battle.mission", None)
                return run["sequence"]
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
        tx.encounter(user, run["char"])
        tx.store(user, "story.battle", dict(run, sequence=seq, helper=helper))
        tx.store(user, "battle.mission", None)
        return seq


def _confirm_tutorial(tx, user, run, payload):
    cost = payload.get("use_stamina")
    if payload.get("cam_mode") is not False or type(cost) is not int or cost != -1:
        raise LookupError("invalid tutorial stamina confirmation")
    # FirstPlayDirector can restart before END. A settled free battle stays
    # settled when the client resends its confirmation on the way to the gift.
    if not run["settled"] and not run.get("confirmed"):
        tx.store(user, "tutorial.battle", dict(run, confirmed=True))
    return None


def _tutorial_battle(db, user, action, payload, area):
    # MyPageResult 0x5EB8A8, 0x5EEBF4: unfinished tutorial uses mode 2.
    with core.transaction(db, Activities) as tx:
        state = tx.tutorial_state(user)
        run = tx.snapshot(user, "tutorial.battle")
        if not state or not run or run["area"] != area or run["replay"] != bool(state[1]):
            raise LookupError("no matching tutorial battle")
        if action == "useStamina":
            return _confirm_tutorial(tx, user, run, payload)
        if (type(payload.get("b_survival")) is not int or payload["b_survival"] != 2
                or type(payload.get("b_sugoroku")) is not int or payload["b_sugoroku"] != 0):
            raise LookupError("invalid tutorial result mode")
        if not run["settled"]:
            if not run["replay"] and not tutorial_rules.advance(tx, user, 8):
                raise LookupError("tutorial unavailable")
            run = dict(run, settled=True)
            tx.store(user, "tutorial.battle", run)
        return _clear_response(battles.spend(tx, user), 1, [], [], 0, 0)


def handle(db, user, action, payload, catalog):
    if action == "battle_return_check":
        # Read the saved key and target from one snapshot. Raid settlement
        # updates the boss before closing other players' outstanding attacks.
        with connect(db) as connection:
            tx = Activities(connection.reader())
            if not isinstance(payload.get("return_key"), str) or not payload["return_key"]:
                raise ValueError("invalid return key")
            raid = tx.snapshot(user, "raid_run")
            requested = payload.get("return_key")
            tutorial = tx.snapshot(user, "tutorial.battle")
            if tutorial and tutorial["key"] == requested:
                return {"battle": not tutorial["settled"], "bigboss": False}
            bigboss = False
            if raid and raid["key"] == requested:
                current = tx.snapshot(raid["owner"], "raid")
                bigboss = bool(current and current["boss"]["uniqueID"] == raid["uid"]
                               and current["boss"]["hp"] and current["boss"]["escapeTime"] > server_clock.unix_seconds())
            story = tx.snapshot(user, "story.battle")
            normal = tx.snapshot(user, "normal.battle")
            ready = tx.snapshot(user, "normal.ready")
            if ready and ("ends" in ready and ready["ends"] <= server_clock.unix_seconds()
                          or ready["lineup"] != battles.lineup(tx, user)):
                ready = None
            battle = any(run and run["key"] == requested for run in (normal, story, ready))
            for slot in ("board.battle", "tough.battle", "survival.battle"):
                run = tx.snapshot(user, slot)
                if run and run["key"] == requested:
                    battle = (battles.resumable(tx, user, run) if slot == "board.battle"
                              else challenge_battles.recoverable(tx, user, slot, run))
                    break
            return {"battle": battle, "bigboss": bigboss}
    pending = not player.is_tutorial_complete(db, user)
    if pending and action not in ("battle_clr", "useStamina"):
        raise LookupError("training locked")
    if action != "battle_clr" and type(payload.get("cam_mode")) is not bool:
        raise ValueError("invalid battle mode")
    if action == "mypage_area":
        if payload.get("cam_mode") is True and type(payload.get("stage_id")) is int:
            if payload["stage_id"] == grace_battles.FLOWER_STAGE:
                with core.transaction(db, Activities) as tx:
                    row = grace_battles.flower_battle(tx, user, catalog)
                    areas = normal_battles.listing(tx, user, {row["area_id"]: row}, row["stage_id"])
                    return {"bSDCampaign": False, "area_array": areas}
            if payload["stage_id"] == grace_battles.STAGE:
                with core.transaction(db, Activities) as tx:
                    rows = grace_battles.rows(catalog)
                    areas = normal_battles.listing(tx, user, rows, payload["stage_id"])
                    return {"bSDCampaign": False, "area_array": areas}
            if payload["stage_id"] == cat_battles.STAGE:
                with core.transaction(db, Activities) as tx:
                    rows = cat_battles.rows(catalog)
                    areas = normal_battles.listing(tx, user, rows, payload["stage_id"])
                    return {"bSDCampaign": False, "area_array": areas}
            if payload["stage_id"] in weekday_battles.STAGES:
                with core.transaction(db, Activities) as tx:
                    rows = normal_battles.weekday_rows(tx, payload["stage_id"], catalog)
                    areas = normal_battles.listing(tx, user, rows, payload["stage_id"])
                    return {"bSDCampaign": False, "area_array": areas}
            if payload["stage_id"] in normal_battles.KEY_STAGES:
                with core.transaction(db, Activities) as tx:
                    entry = normal_battles.KEY_STAGES[payload["stage_id"]]
                    rows = normal_battles.key_rows(tx, user, catalog, entry)
                    areas = normal_battles.listing(tx, user, rows, entry.stage)
                    return {"bSDCampaign": False, "area_array": areas}
            rows = story_progress.parts(db)
            areas = [area for stage_info, area, _ in _stories(db, user, rows)
                     if stage_info["stage_id"] == payload["stage_id"]]
            if areas or any(row["stage_info"]["stage_id"] == payload["stage_id"] for row in rows.values()):
                return {"bSDCampaign": False, "area_array": areas}
        if payload["cam_mode"] is False and type(payload.get("stage_id")) is int:
            rows = normal_battles.schedule(db, user, catalog)
            with core.transaction(db, Activities) as tx:
                areas = normal_battles.listing(tx, user, rows, payload["stage_id"], catalog=catalog)
                return {"bSDCampaign": False, "area_array": areas}
        raise LookupError("missing battle area")
    area = payload.get("area_id")
    # GamePuzzle 0x524834–0x524844 passes the course morale cost with
    # area_id=-1 for survival. The stage ID is only used for the result.
    if action == "useStamina" and type(area) is int and area == -1 and not pending:
        with connect(db) as connection:
            reader = Activities(connection.reader())
            return challenge_battles.survival_stamina(reader, user, payload)
    if type(area) is not int or not 0 < area < 2**31:
        raise ValueError("invalid area ID")
    if pending or action == "battle_clr" and payload.get("b_survival") == 2:
        return _tutorial_battle(db, user, action, payload, area)
    if area in challenge_battles.TOUGH_AREAS.values() and action == "battle_clr":
        with core.transaction(db, Activities) as tx:
            return challenge_battles.tough_clear(tx, user, payload, area)
    if area in challenge_battles.SURVIVAL:
        if action != "battle_clr":
            raise LookupError("invalid survival request")
        # Two first completions can both lock the gap for survival.wins.
        with battles.write_gate, core.transaction(db, Activities) as tx:
            return challenge_battles.survival_battle(tx, user, payload, area)
    if area in event_battles.AREA.values() and action == "battle_clr":
        with battles.write_gate, core.transaction(db, Activities) as tx:
            return event_battles.clear(tx, user, payload, catalog)
    if area == event_battles.AREA["quest"] and action == "useStamina":
        with core.transaction(db, Activities) as tx:
            return event_battles.quest_stamina(tx, user, payload)
    if action == "battle_clr" and (payload.get("b_survival") or payload.get("b_sugoroku")):
        raise LookupError("unsupported battle mode")
    if (area in normal_battles.KEY_AREAS or area in weekday_battles.AREAS
            or area in grace_battles.AREAS or area in cat_battles.AREAS):
        return _ordinary_battle(db, user, action, payload, catalog, area)
    if payload.get("cam_mode") is True or action == "battle_clr" and area in story_progress.STORY_IDS:
        rows = story_progress.parts(db)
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
        raise LookupError("battle area unavailable")
    return _ordinary_battle(db, user, action, payload, catalog, area)
