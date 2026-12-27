"""v63000 ordinary battles with a bundled campaign and optional operator schedule."""

import json
import secrets
from pathlib import Path

import database.activities
import database.gacha
import database.player
from game import battle_drops, battles, character_sources, gacha, gifts, puzzle_rules, server_clock
from game import story_progress, tutorial_catalog, weekday_battles


_CARDS = {(row["number"], row["model"]): row for row in character_sources.research_data.fc2
          if row.get("model")}
_ELEMENTS = {"炎": 0, "氷": 1, "嵐": 2, "聖": 3, "魔": 4}
KEY_STAGE, KEY_AREA = 632, 63201
KEY_MINUTES = 30
KEY_ITEM = 25


def _key_battle():
    waves = [dict(chara_id=key, lv=2, source_no=key, turns=3) for key in (21, 25, 29)]
    return dict(stage_id=KEY_STAGE, stage_name="銅ダルマの鍵", adv_part_id=0, no_story=True,
                area_id=KEY_AREA, area_name="足軽", requires=[], area_consumption=2, money=150, exp=25,
                bg_id=1, bgm_id=1, boss_bgm_id=2, game_time=60, enemies=waves,
                drops=[dict(wave=i, slot=0, char_id=e["chara_id"], chance=100) for i, e in enumerate(waves, 1)])


def key_open(tx, user):
    return tx.value(user, "keybattle.until") > server_clock.unix_seconds()


def key_battle(tx, user, catalog, *, locked=False):
    if not locked and not key_open(tx, user):
        raise LookupError("key required")
    row = _key_battle()
    try:
        battle_drops.validate(row, catalog)
        for enemy in row["enemies"]:
            _enemy_param(enemy, catalog)
    except (KeyError, TypeError, ValueError) as error:
        raise LookupError("missing key battle data") from error
    return row


def campaign(tx, user, catalog):
    row = key_battle(tx, user, catalog, locked=True)
    stage, = listing(tx, user, {KEY_AREA: row})
    if key_open(tx, user):
        stage.update(cam_end_date=tx.value(user, "keybattle.until"))
    else:
        stage.update(used_key_type=1, used_key_num=1, minute_limit=KEY_MINUTES)
    today, end = weekday_battles.today()
    stages = [stage]
    try:
        rows = weekday_rows(tx, today, catalog)
    except LookupError:
        # Missing event content must not advertise an unplayable event or
        # hide the independently configured key battle.
        return stages
    daily, = listing(tx, user, rows)
    daily.update(cam_end_date=end)
    return stages + [daily]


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
    if type(stage) is not int or stage != KEY_STAGE:
        return dict(iResultNo=1)
    key_battle(tx, user, catalog, locked=True)
    if not key_open(tx, user):
        if not tx.item_count(user, KEY_ITEM):
            return dict(iResultNo=1)
        if tx.consume(user, KEY_ITEM, 1) != KEY_ITEM:
            raise LookupError("incorrect key")
        tx.put(user, "keybattle.until", server_clock.unix_seconds()+KEY_MINUTES*60)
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
            or tx.consume(user, item, 1) != item):
        raise LookupError("persuasion unavailable")
    success = secrets.randbelow(100) < {5: 25, 6: 50, 7: 100}[item]
    if success:
        gacha.grant_unit(database.gacha.GachaTransaction(tx.definition_connection()), user, catalog, char, level=level)
    tx.store(user, "battle.capture", None)
    return dict(success=success)


def _number(value, minimum=1):
    return type(value) is int and minimum <= value < 2**31


def _enemy_param(enemy, catalog):
    source = catalog[enemy["chara_id"]]
    param = dict(source["param"], em_race=1)
    if "source_no" in enemy:
        if not _number(enemy["source_no"]) or not _number(enemy["turns"]):
            raise ValueError("invalid campaign profile")
        # A source number never selects a unit. Both the requested character
        # and its catalog model must agree with the reference.
        card = _CARDS[enemy["source_no"], source["model_id"]]
        # Project balancing policy, derived from the three starters. See
        # docs/NORMAL_CAMPAIGN.md. Never change the player character definition.
        hp = min(card["hp"], 35 * enemy["lv"])
        attack = min(card["attack"], 16 * enemy["lv"])
        param.update(em_name=card["name"], em_attribute=_ELEMENTS[card["attribute"]],
                     em_cnt=enemy["turns"], atk_num=1, em_def=0, em_defrate=1.0,
                     em_hpmini=hp, em_hpmax=hp, em_hpnow=hp, em_hprate=1.0,
                     em_atmini=attack, em_atmax=attack, em_atrate=1.0)
    return param


def schedule(db, user, catalog):
    try:
        try:
            source = (db.runtime / "battle_v63000.json").read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            source = Path(__file__).with_name("normal_campaign.json").read_text(encoding="utf-8")
        raw = json.loads(source)
        if not isinstance(raw, list) or not raw:
            raise ValueError("expected ordinary battle areas")
        rows, names = {}, {}
        available = set(gacha.pool_ids(catalog))
        for row in raw:
            if not isinstance(row, dict):
                raise ValueError("expected area")
            area, stage = row["area_id"], row["stage_id"]
            identity = row["stage_name"], row["adv_part_id"]
            if (not all(_number(row[k]) for k in ("area_id", "stage_id", "area_consumption",
                                                   "bg_id", "bgm_id", "boss_bgm_id", "game_time"))
                    or not all(_number(row[k], 0) for k in ("money", "exp", "adv_part_id"))
                    or type(row.get("no_story", False)) is not bool
                    or not _number(row.get("capture_percent", 0), 0) or row.get("capture_percent", 0) > 100
                    or row.get("no_story") and row["adv_part_id"] != 0
                    or area in rows or area in story_progress.STORY_IDS or area == KEY_AREA
                    or area in battles.EVENT_AREAS or area in weekday_battles.AREAS
                    or not all(isinstance(row[k], str) and row[k].strip() for k in ("stage_name", "area_name"))
                    or names.setdefault(stage, identity) != identity
                    or not isinstance(row["requires"], list)
                    or any(not _number(k) or k not in rows for k in row["requires"])
                    or not isinstance(row["enemies"], list) or not row["enemies"]):
                raise ValueError("invalid area or prerequisites")
            for enemy in row["enemies"]:
                if (not isinstance(enemy, dict) or not _number(enemy["chara_id"])
                        or enemy["chara_id"] not in available or not _number(enemy["lv"])
                        or enemy["lv"] > catalog[enemy["chara_id"]]["param"]["em_maxlv"]):
                    raise ValueError("invalid battle enemy")
                _enemy_param(enemy, catalog)
            if row.get("capture_percent"):
                boss = row["enemies"][-1]["chara_id"]
                if not gifts.available(boss, catalog.get(boss)):
                    raise ValueError("unavailable boss")
            battle_drops.validate(row, catalog)
            rows[area] = row
        if any(row["adv_part_id"] for row in raw):
            parts = story_progress.parts(db, user)
            played = database.player.played_story_events(db, user)
            unlocked = story_progress.unlocked(db, user, played, parts)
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
                row["locked"] = part["advPartId"] not in unlocked
        return rows
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as exc:
        raise LookupError("missing or invalid battle_v63000.json") from exc


def no_story(db, user, catalog, area):
    # MyPageBattle always waits for this parallel query. Only an explicit
    # eventless assignment allows it to proceed directly to MoveBattle.
    if not _number(area) or not database.player.is_tutorial_complete(db, user):
        return None
    try:
        if area in weekday_battles.AREAS:
            with database.activities.transaction(db) as tx:
                row = weekday_rows(tx, area // 100, catalog)[area]
        elif area == KEY_AREA:
            with database.activities.transaction(db) as tx:
                row = key_battle(tx, user, catalog)
        else:
            row = schedule(db, user, catalog).get(area)
    except LookupError:
        return None
    if not row or not row.get("no_story") or row.get("locked"):
        return None
    with database.activities.transaction(db) as tx:
        if any(not tx.value(user, f"battle.clear.{key}") for key in row["requires"]):
            return None
    return dict(advPartId=0, area_id=area, top_event_id=0, start_event_id=0, end_event_id=0, home_event_id=0)


def listing(tx, user, rows, stage=None, *, catalog=None):
    cleared = {area for area in rows if tx.value(user, f"battle.clear.{area}")}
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
                                   clr_flag=int(done), new_flag=int(not done), event_inf=None,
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
    waves = [dict(stage_id=row["stage_id"], area_id=row["area_id"], battle_id=i,
                  bg_id=row["bg_id"], game_time=row["game_time"], target_id=enemy["chara_id"],
                  em_lv=enemy["lv"], em_nummini=1, em_nummax=1, drop_drm=battle_drops.rate(row, i),
                  drop_item=battle_drops.rate(row, i, material=True))
             for i, enemy in enumerate(row["enemies"], 1)]
    return dict(area_id=row["area_id"], area_name=row["area_name"], area_consumption=row["area_consumption"],
                area_ryo=row["money"], area_ryorate=1.0, area_bossgetrate=0.0, gacha_free=False,
                battle_array=waves, bgm_id=row["bgm_id"], boss_bgm_id=row["boss_bgm_id"])


def sequence(row, catalog, key):
    waves = []
    for enemy in row["enemies"]:
        char = enemy["chara_id"]
        param = _enemy_param(enemy, catalog)
        seq = tutorial_catalog.battle_response({"char_id": char, "lv": enemy["lv"]}, char, param)["battleSeq"]
        waves.extend(seq["battle_sequence"])
    waves[-1]["slot_array"][0]["boss"] = True
    seq.update(return_key=key, battle_sequence=waves, block_y=battles.board(key))
    return seq
