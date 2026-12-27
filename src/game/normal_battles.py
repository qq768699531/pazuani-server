"""Explicit v63000 ordinary battles. No built-in test encounters or prize tables."""

import json

import database.player
from game import battles, gacha, story_progress, tutorial_catalog


def _number(value, minimum=1):
    return type(value) is int and minimum <= value < 2**31


def schedule(db, user, catalog):
    try:
        raw = json.loads((db.runtime / "battle_v63000.json").read_text(encoding="utf-8-sig"))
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
                    or area in rows or area in story_progress.STORY_IDS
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


def listing(tx, user, rows, stage=None):
    cleared = {area for area in rows if tx.value(user, f"battle.clear.{area}")}
    stages, areas = {}, []
    for area, row in rows.items():
        key = row["stage_id"]
        if row.get("locked") or not cleared.issuperset(row["requires"]):
            continue
        if stage is None:
            if key not in stages:
                done = all(i in cleared for i, r in rows.items() if r["stage_id"] == key)
                stages[key] = dict(stage_id=key, stage_name=row["stage_name"], adv_part_id=row["adv_part_id"],
                                   clr_flag=int(done), new_flag=int(not done), event_inf=None,
                                   get_item_id=0, get_item_num=0, cam_end_date=0, gacha_free=0,
                                   icon_type=0, used_key_type=0, used_key_num=0, minute_limit=0,
                                   only_onceday=0, mode_grace=0)
        elif stage == key:
            areas.append(dict(area_id=area, area_name=row["area_name"],
                              area_consumption=row["area_consumption"], num_battle=len(row["enemies"]),
                              clr_flag=int(area in cleared), new_flag=int(area not in cleared), gacha_free=0))
    return list(stages.values()) if stage is None else areas


def preview(row):
    waves = [dict(stage_id=row["stage_id"], area_id=row["area_id"], battle_id=i,
                  bg_id=row["bg_id"], game_time=row["game_time"], target_id=enemy["chara_id"],
                  em_lv=enemy["lv"], em_nummini=1, em_nummax=1, drop_drm=0.0, drop_item=0.0)
             for i, enemy in enumerate(row["enemies"], 1)]
    return dict(area_id=row["area_id"], area_name=row["area_name"], area_consumption=row["area_consumption"],
                area_ryo=row["money"], area_ryorate=1.0, area_bossgetrate=0.0, gacha_free=False,
                battle_array=waves, bgm_id=row["bgm_id"], boss_bgm_id=row["boss_bgm_id"])


def sequence(row, catalog, key):
    waves = []
    for enemy in row["enemies"]:
        char = enemy["chara_id"]
        param = dict(catalog[char]["param"], em_race=1)
        seq = tutorial_catalog.battle_response({"char_id": char, "lv": enemy["lv"]}, char, param)["battleSeq"]
        waves.extend(seq["battle_sequence"])
    waves[-1]["slot_array"][0]["boss"] = True
    seq.update(return_key=key, battle_sequence=waves, block_y=battles.board(key))
    return seq
