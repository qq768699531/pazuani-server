"""v63000 ordinary battles from the published schedule."""
# 战报中的両和经验按敌人累计。整场奖励放在末波，避免休战菜单提前重复显示。
# [资料来源](../../docs/SOURCES.md#活动与协战)

import secrets
from dataclasses import dataclass

from database import core
from database.activities import Activities
import database.campaigns
from game import special_hunts
from game import (
    battle_drops, battles, cat_battles, character_inventory, counters, gacha, gifts, grace_battles, player,
    puzzle_rules, server_clock, stage_rewards, story_progress, tutorial_catalog, weekday_battles,
)
from game.domain.numeric_rules import is_client_int
from game.player import consume_item, usable_item_count


# Inferred from the 2012 player report. Hours are UTC, labels are the
# original MyPage messages for the two kinds of ordinary stage bonus.
_EVENING = {"money": (11, "獲得金額倍増"), "daruma": (12, "ドロップ率アップ")}


@dataclass(frozen=True)
class _KeyBattle:
    stage: int
    areas: tuple[int, ...]
    key_type: int
    item: int
    minutes: int
    title: str

    @property
    def timer(self):
        return f"keybattle.{self.stage}.until"


# MyPageBattle 0x5B86BC–0x5B89D0. The two hunt costs and the 60 minutes
# come from a 2016 player report.
_COPPER = _KeyBattle(632, (63201,), 1, 25, 30, "銅ダルマの鍵")
_SILVER = _KeyBattle(633, (63301, 63302), 2, 26, 60, "たぬき狩り")
KEY_STAGES = {entry.stage: entry for entry in (_COPPER, _SILVER)}
KEY_AREAS = {area: entry for entry in KEY_STAGES.values() for area in entry.areas}

# Character, book number, HP, attack and turn interval. The 35-stamina
# player's two samples yielded 36 bronze and 11 silver raccoons in 25 runs.
_HUNT = ((425, 208, 50000, 1200, 3), (426, 209, 80000, 3200, 1),
         (788, 739, 60000, 1200, 3), (789, 740, 90000, 3200, 2), (790, 741, 100000, 3400, 2))


def _hunt_waves(tx, user, area, rates):
    hard = area == _SILVER.areas[1]
    thresholds = (35, 61, 90, 99, 100) if hard else (45, 70, 96, 100, 100)
    weights = [(end - start) * max(0, 100 + rates.get(f"attract{char}", 0) - rates.get(f"avoid{char}", 0))
               for (char, *_), start, end in zip(_HUNT, (0, *thresholds), thresholds)]
    total = sum(weights)
    # 保留原来的百分位抽签，技能改变区间，不再重新抽签。
    thresholds = [sum(weights[:i]) * 100 for i in range(1, len(weights) + 1)]
    # Freeze the five opponents with the normal reward rolls. The debit
    # clears the same slot so changing areas cannot reroll the opponents.
    slot = f"battle.rolls.{area}"
    rolls = tx.snapshot(user, slot) or {}
    if "hunt" not in rolls:
        rolls["hunt"] = [secrets.randbelow(100) for _ in range(5)]
        tx.store(user, slot, rolls)
    waves = []
    for i, roll in enumerate(rolls["hunt"]):
        char, book, hp, atk, turns = next(enemy for limit, enemy in zip(thresholds, _HUNT) if roll * total < limit)
        if i == 4:
            hp = 720000
        waves.append(dict(chara_id=char, source_no=book, lv=1, turns=turns,
                          hp=hp if hard else hp // 2, attack=atk if hard else atk // 2))
    return waves


def _profile(source, book):
    card = source["battle_profile"]
    if card["book_no"] != book or card["model_id"] != source["model_id"]:
        raise ValueError("campaign profile does not match model")
    return card


def _key_rows(entry, catalog, *, encounter=None):
    rows = {}
    try:
        if entry == _SILVER:
            for char, book, *_ in _HUNT:
                if not gifts.available(char, catalog.get(char)) or catalog[char]["collection_no"] != book:
                    raise ValueError("missing hunt character")
                _profile(catalog[char], book)
        for area in entry.areas:
            if entry == _COPPER:
                name, cost, money, xp, chance = "足軽", 2, 150, 25, 100
                waves = [dict(chara_id=key, lv=2, source_no=key, turns=3) for key in (21, 25, 29)]
            else:
                name, cost = ("上級", 25) if area == entry.areas[0] else ("超級", 35)
                money, xp, chance = cost ** 2 * 20, cost ** 2 * 4, 50
                waves = encounter if encounter else [
                    dict(chara_id=char, source_no=book, lv=1, turns=turns, hp=hp, attack=atk)
                    for char, book, hp, atk, turns in _HUNT]
            row = dict(stage_id=entry.stage, stage_name=entry.title, adv_part_id=0, no_story=True,
                       area_id=area, area_name=name, requires=[], area_consumption=cost, money=money, exp=xp,
                       bg_id=1, bgm_id=1, boss_bgm_id=2, game_time=60, enemies=waves,
                       drops=[dict(wave=i, slot=0, char_id=enemy["chara_id"], chance=chance)
                              for i, enemy in enumerate(waves, 1)])
            battle_drops.validate(row, catalog)
            for enemy in waves:
                _enemy_param(enemy, catalog)
            rows[area] = row
    except (KeyError, TypeError, ValueError) as error:
        raise LookupError("missing key battle data") from error
    return rows


def key_rows(tx, user, catalog, entry, *, area=None, rates=None):
    end = tx.value(user, entry.timer)
    if end <= server_clock.unix_seconds():
        raise LookupError("key required")
    waves = _hunt_waves(tx, user, area, rates or {}) if area and entry == _SILVER else None
    rows = _key_rows(entry, catalog, encounter=waves)
    for row in rows.values():
        row["ends"] = end
    return rows


def campaign(tx, user, catalog):
    stages = []
    for entry in KEY_STAGES.values():
        try:
            rows = _key_rows(entry, catalog)
        except LookupError:
            # A missing reward must not hide independent campaigns.
            continue
        stage, = listing(tx, user, rows)
        end = tx.value(user, entry.timer)
        if end > server_clock.unix_seconds():
            stage.update(cam_end_date=end)
        else:
            stage.update(used_key_type=entry.key_type, used_key_num=1, minute_limit=entry.minutes)
        stages.append(stage)
    try:
        rows = cat_battles.rows(catalog)
    except LookupError:
        pass
    else:
        cats, = listing(tx, user, rows)
        cats.update(cam_end_date=rows[cat_battles.AREAS[0]]["ends"])
        stages.append(cats)
    stages.extend(listing(tx, user, special_hunts.rows(catalog)))
    today, end = weekday_battles.today()
    try:
        rows = weekday_rows(tx, today, catalog)
    except LookupError:
        # Missing event content must not advertise an unplayable event or
        # hide the independently configured key battle.
        return stages
    daily, = listing(tx, user, rows)
    daily.update(cam_end_date=end)
    stages.insert(1, daily)
    return stages


def weekday_rows(tx, stage, catalog):
    rows = weekday_battles.rows(stage)
    try:
        for row in rows.values():
            for enemy in row["enemies"]:
                _enemy_param(enemy, catalog)
            battle_drops.validate(row, catalog)
        battle_drops.validate_materials(tx, rows.values())
    except (KeyError, TypeError, ValueError) as error:
        raise LookupError("invalid weekday content") from error
    return rows


def unlock(tx, user, data, catalog):
    stage = data.get("val00")
    if type(stage) is int and stage == grace_battles.FLOWER_STAGE:
        return grace_battles.unlock(tx, user, catalog)
    if type(stage) is not int or stage not in KEY_STAGES:
        return dict(iResultNo=1)
    entry = KEY_STAGES[stage]
    _key_rows(entry, catalog)
    now = server_clock.unix_seconds()
    if tx.value(user, entry.timer) <= now:
        if not usable_item_count(tx, user, entry.item):
            return dict(iResultNo=1)
        if consume_item(tx, user, entry.item, 1) != entry.item:
            raise LookupError("incorrect key")
        counters.put(tx, user, entry.timer, now + entry.minutes * 60)
    return dict(iResultNo=0)


def capture_offer(tx, user, row, catalog, rates):
    if not row.get("capture_percent"):
        return None
    boss = row["enemies"][-1]
    try:
        price, _, _, _ = gacha.boss_pool(tx, catalog, boss["chara_id"], server_clock.unix_seconds())
    except LookupError:
        # A missing or closed pool only removes the capture offer, not the stage.
        return None
    chance = 1.0 if not tx.value(user, f"battle.clear.{row['area_id']}") else row["capture_percent"]/100
    return dict(chance=puzzle_rules.boss_chance(rates, chance),
                free=price == 0 or gacha.boss_free(tx, user, boss["chara_id"]))


def capture(tx, user, row, catalog, offer, seq):
    if not offer:
        return None
    area = row["area_id"]
    slot = f"battle.rolls.{area}"
    rolls = tx.snapshot(user, slot) or {}
    if "boss" not in rolls:
        rolls["boss"] = secrets.randbelow(10000)
        tx.store(user, slot, rolls)
    if rolls["boss"] >= round(10000 * offer["chance"]):
        return None
    boss = row["enemies"][-1]
    char = boss["chara_id"]
    seq["boss_get_info"] = dict(get_flag=True, boss_param=catalog[char]["param"], lv=boss["lv"],
                                 boss_gacha_free=offer["free"])
    return dict(char=char, level=boss["lv"], area=area, key=seq["return_key"])


def persuade(tx, user, data, catalog):
    offer = tx.snapshot(user, "battle.capture")
    item, char, level = (data.get(field) for field in ("itemNo", "charId", "charLv"))
    if (not offer or any(type(value) is not int for value in (item, char, level))
            or item not in (5, 6, 7) or (char, level) != (offer["char"], offer["level"])):
        raise LookupError("no matching captive")
    gacha.boss_pool(tx, catalog, char, server_clock.unix_seconds())
    reward = dict(kind="character", id=char, amount=1, level=level)
    if (not gifts.available(char, catalog.get(char)) or not gifts.fits(tx, user, [reward], {}, {})
            or consume_item(tx, user, item, 1) != item):
        raise LookupError("persuasion unavailable")
    success = secrets.randbelow(100) < {5: 25, 6: 50, 7: 100}[item]
    if success:
        character_inventory.GrantBatch(tx, user, catalog).grant(char, level=level)
    tx.store(user, "battle.capture", None)
    return dict(success=success)


def _enemy_param(enemy, catalog):
    source = catalog[enemy["chara_id"]]
    param = dict(source["param"], em_race=1)
    fixed = "hp" in enemy or "attack" in enemy
    if "start_turns" in enemy and not is_client_int(enemy["start_turns"], 1):
        raise ValueError("invalid initial attack countdown")
    if fixed and ("source_no" not in enemy or not is_client_int(enemy["hp"], 1) or not is_client_int(enemy["attack"], 1)):
        raise ValueError("incomplete battle attributes")
    if "source_no" in enemy:
        if not is_client_int(enemy["source_no"], 1) or not is_client_int(enemy["turns"], 1):
            raise ValueError("invalid campaign profile")
        # A source number never selects a unit. Both the requested character
        # and its catalog model must agree with the reference.
        card = _profile(source, enemy["source_no"])
        # Balance only the encounter copy against the three starters.
        if fixed:
            # The FC2 route includes enemies above the level cap of an
            # obtainable unit. Only the battle copy has independent stats.
            hp, attack = enemy["hp"], enemy["attack"]
            param["em_maxlv"] = max(enemy["lv"], param["em_maxlv"])
        else:
            hp = min(card["hp"], 35 * enemy["lv"])
            attack = min(card["attack"], 16 * enemy["lv"])
        # Honor reviewed names (including alternate spellings) when the
        # catalog and the profile identify the same collection entry.
        name = source["name"] if source["collection_no"] == enemy["source_no"] else card["name"]
        # BattleSlot adds (lv - 1) * rate even when the endpoints match.
        growth = 0.0 if fixed else 1.0
        param.update(em_name=name, em_attribute=card["attribute"],
                     em_cnt=enemy["turns"], atk_num=1, em_def=0, em_defrate=growth,
                     em_hpmini=hp, em_hpmax=hp, em_hpnow=hp, em_hprate=growth,
                     em_atmini=attack, em_atmax=attack, em_atrate=growth)
    return param


def _formation(leader):
    if not isinstance(leader, dict):
        raise ValueError("invalid battle enemy")
    companions = leader.get("companions", [])
    # Android 6.3.0 GameBattleData.GetEnemyAliveNum iterates slots 0–5.
    if (not isinstance(companions, list) or len(companions) > 5
            or any(not isinstance(unit, dict) or "companions" in unit for unit in companions)):
        raise ValueError("invalid battle formation")
    return (leader, *companions)


def validate_schedule(db, raw, catalog):
    if not isinstance(raw, list) or not raw:
        raise ValueError("expected ordinary battle areas")
    rows, names = {}, {}
    available = set(gacha.pool_ids(catalog))
    for row in raw:
        if not isinstance(row, dict):
            raise ValueError("expected area")
        area, stage = row["area_id"], row["stage_id"]
        identity = row["stage_name"], row["adv_part_id"], row.get("evening_bonus")
        if (not all(is_client_int(row[k], 1) for k in ("area_id", "stage_id", "area_consumption",
                                               "bg_id", "bgm_id", "boss_bgm_id", "game_time"))
                or not all(is_client_int(row[k]) for k in ("money", "exp", "adv_part_id"))
                or type(row.get("no_story", False)) is not bool
                or "evening_bonus" in row and row["evening_bonus"] not in _EVENING
                or row.get("evening_bonus") == "money" and row["money"] >= 2**30
                or not is_client_int(row.get("capture_percent", 0)) or row.get("capture_percent", 0) > 100
                or row.get("no_story") and row["adv_part_id"] != 0
                or area in rows or area in story_progress.STORY_IDS or area in KEY_AREAS
                or area in battles.EVENT_AREAS or area in weekday_battles.AREAS
                or area in grace_battles.AREAS or area in cat_battles.AREAS
                or area in special_hunts.AREAS or stage in (special_hunts.STAGE, special_hunts.TICKET_STAGE)
                or not all(isinstance(row[k], str) and row[k].strip() for k in ("stage_name", "area_name"))
                or names.setdefault(stage, identity) != identity
                or not isinstance(row["requires"], list)
                or any(not is_client_int(k, 1) or k not in rows for k in row["requires"])
                or not isinstance(row["enemies"], list) or not row["enemies"]):
            raise ValueError("invalid area or prerequisites")
        if "first_clear_item" in row:
            stage_rewards.validate(row["first_clear_item"])
        for leader in row["enemies"]:
            for enemy in _formation(leader):
                if (not is_client_int(enemy["chara_id"], 1) or enemy["chara_id"] not in available
                        or not is_client_int(enemy["lv"], 1)
                        or enemy["lv"] > (100 if "hp" in enemy else catalog[enemy["chara_id"]]["param"]["em_maxlv"])):
                    raise ValueError("invalid battle enemy")
                _enemy_param(enemy, catalog)
        if row.get("capture_percent"):
            boss = row["enemies"][-1]["chara_id"]
            if (not gifts.available(boss, catalog.get(boss))
                    or row["enemies"][-1]["lv"] > catalog[boss]["param"]["em_maxlv"]):
                raise ValueError("unavailable boss")
        battle_drops.validate(row, catalog)
        rows[area] = row
    parts, assignments = {}, {}
    if any(row["adv_part_id"] for row in raw):
        parts = story_progress.catalog(db).parts
        mappings = {(p["stage_info"]["adv_part_id"], p["area_id"]): p for p in parts.values()}
        for area, row in rows.items():
            if not row["adv_part_id"]:
                continue
            part = mappings[row["adv_part_id"], area]
            if (part["stage_info"]["stage_id"] != row["stage_id"]
                    or part["area_info"]["area_consumption"] != row["area_consumption"]
                    or part["area_info"]["num_battle"] != len(row["enemies"])
                    or not any(part[field] > 0 for field in story_progress.EVENTS)):
                raise ValueError("battle and story assignments disagree")
            assignments[area] = part["advPartId"]
    return rows, parts, assignments


def schedule(db, user, catalog, *, reader=None):
    try:
        raw = database.campaigns.ordinary(db if reader is None else reader)
        rows, parts, assignments = validate_schedule(db, raw, catalog)
        if assignments:
            played = player.played_story_events(db, user)
            unlocked = story_progress.unlocked(db, user, played, parts)
            for area, part in assignments.items():
                rows[area]["locked"] = part not in unlocked
        return rows
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        raise LookupError("missing or invalid ordinary battle schedule") from exc


def battle_area(db, tx, user, catalog, area, *, roll_hunt, rates=None):
    ordinary = False
    if area == grace_battles.FLOWER_AREA:
        row = grace_battles.flower_battle(tx, user, catalog)
    elif area in grace_battles.REGULAR:
        row = grace_battles.rows(catalog)[area]
    elif area in special_hunts.AREAS:
        row = (special_hunts.encounter(tx, user, area, catalog, rates) if roll_hunt
               else special_hunts.row(area, catalog))
    elif area in cat_battles.AREAS:
        row = cat_battles.rows(catalog)[area]
    elif area in weekday_battles.AREAS:
        row = weekday_rows(tx, area // 100, catalog)[area]
    elif area in KEY_AREAS:
        # 并行的剧情查询只确认入口，银猎场的敌阵留给战斗请求生成。
        rows = key_rows(tx, user, catalog, KEY_AREAS[area], area=area if roll_hunt else None, rates=rates)
        row = rows[area]
    else:
        ordinary = True
        row = schedule(db, user, catalog, reader=tx).get(area)
    if row is None:
        raise LookupError("unknown ordinary battle area")
    if row.get("locked") or any(not tx.value(user, f"battle.clear.{key}") for key in row["requires"]):
        raise LookupError("locked area")
    return row, ordinary


def no_story(db, user, catalog, area):
    # MyPageBattle always waits for this parallel query. Only an explicit
    # eventless assignment allows it to proceed directly to MoveBattle.
    if not is_client_int(area, 1) or not player.is_tutorial_complete(db, user):
        return None
    try:
        with core.transaction(db, Activities) as tx:
            row, _ = battle_area(db, tx, user, catalog, area, roll_hunt=False)
    except LookupError:
        return None
    if not row.get("no_story"):
        return None
    return dict(advPartId=0, area_id=area, top_event_id=0, start_event_id=0, end_event_id=0, home_event_id=0)


def _stage_event(row, now):
    kind = row.get("evening_bonus")
    if not kind:
        return None
    hour, title = _EVENING[kind]
    remaining = (hour + 1) * 3600 - now % 86400
    if not 0 < remaining <= 3600:
        return None
    return dict(eventtype_name=title, eventtype_txt=title, darumarate=2.0 if kind == "daruma" else 1.0,
                ryorate=2.0 if kind == "money" else 1.0, exprate=1.0, area_ryorate=1.0, puzzle_mission_difficulty=0,
                last_second=remaining)


def apply_bonus(row, rates):
    # Fold into the server-side snapshot once, before integer rounding of
    # preview/drop rates. An already issued sequence keeps its original rates.
    event = _stage_event(row, server_clock.unix_seconds())
    if not event:
        return row, rates
    if row["evening_bonus"] == "money":
        return dict(row, money=row["money"] * 2), rates
    return row, dict(rates, daruma=rates.get("daruma", 10000) * 2)


def listing(tx, user, rows, stage=None, *, catalog=None):
    cleared = {area for area in rows if tx.value(user, f"battle.clear.{area}")}
    now = server_clock.unix_seconds()
    stages, areas = {}, []
    for area, row in rows.items():
        key = row["stage_id"]
        if row.get("locked") or not cleared.issuperset(row["requires"]):
            continue
        offer = capture_offer(tx, user, row, catalog, {}) if catalog and row.get("capture_percent") else None
        free = int(bool(offer and offer["free"]))
        if stage is None:
            if key not in stages:
                done = all(i in cleared for i, r in rows.items() if r["stage_id"] == key)
                stages[key] = dict(stage_id=key, stage_name=row["stage_name"], adv_part_id=row["adv_part_id"],
                                   clr_flag=int(done), new_flag=int(not done), event_inf=_stage_event(row, now),
                                   get_item_id=0, get_item_num=0, cam_end_date=0, gacha_free=0,
                                   icon_type=0, used_key_type=0, used_key_num=0, minute_limit=0,
                                   only_onceday=0, mode_grace=0)
            if free:
                stages[key]["gacha_free"] = free
        elif stage == key:
            areas.append(dict(area_id=area, area_name=row["area_name"],
                              area_consumption=row["area_consumption"], num_battle=len(row["enemies"]),
                              clr_flag=int(area in cleared), new_flag=int(area not in cleared), gacha_free=free))
    return list(stages.values()) if stage is None else areas


def preview(row):
    waves = []
    for i, leader in enumerate(row["enemies"], 1):
        count = len(_formation(leader))
        waves.append(dict(stage_id=row["stage_id"], area_id=row["area_id"], battle_id=i,
                          bg_id=row["bg_id"], game_time=row["game_time"], target_id=leader["chara_id"],
                          em_lv=leader["lv"], em_nummini=count, em_nummax=count,
                          drop_drm=battle_drops.rate(row, i), drop_item=battle_drops.rate(row, i, material=True)))
    return dict(area_id=row["area_id"], area_name=row["area_name"], area_consumption=row["area_consumption"],
                area_ryo=row["money"], area_ryorate=1.0,
                area_bossgetrate=0.0, gacha_free=False,
                battle_array=waves, bgm_id=row["bgm_id"], boss_bgm_id=row["boss_bgm_id"])


def sequence(row, catalog, key):
    waves = []
    for number, leader in enumerate(row["enemies"], 1):
        for position, enemy in enumerate(_formation(leader)):
            char = enemy["chara_id"]
            param = _enemy_param(enemy, catalog)
            if row["area_id"] in special_hunts.AREAS:
                special_hunts.balance(param, char, number)
            # GameCockpit (0x7B35EC、0x7B3618) 逐敌读取両和经验、应用技能并截断。
            # 普通关和活动关共用结算，基础奖励集中到末波主将，避免逐个取整产生差额。
            final_leader = number == len(row["enemies"]) and position == 0
            param.update(em_money=row["money"] if final_leader else 0,
                         em_exp=row["exp"] if final_leader else 0)
            seq = tutorial_catalog.battle_response({"char_id": char, "lv": enemy["lv"]}, char, param)["battleSeq"]
            wave, = seq["battle_sequence"]
            if "start_turns" in enemy:
                wave["slot_array"][0]["em_startcnt"] = enemy["start_turns"]
            if position == 0:
                waves.append(wave)
            else:
                slot, = wave["slot_array"]
                waves[-1]["slot_array"].append(dict(slot, slot=position))
    waves[-1]["slot_array"][0]["boss"] = True
    seq.update(return_key=key, battle_sequence=waves, block_y=battles.board(key))
    return seq
