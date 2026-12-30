"""导入原包剧情分配与角色记录。[原包依据](../docs/evidence/EVENT_SCRIPTS.md)"""

import json
from pathlib import Path

from game.domain.numeric_rules import is_client_int
from game.story_progress import STORY_IDS, valid_conditions
from game.tutorial_catalog import STORY_FIELDS


def _parse(raw):
    if not isinstance(raw, dict) or not all(isinstance(raw.get(k), list) for k in ("parts", "characters")):
        raise ValueError("expected parts and characters arrays")
    rows, actors = {}, {}
    assignments = set()
    for row in raw["parts"]:
        if not isinstance(row, dict):
            raise ValueError("invalid story part")
        stage, area, response = (row.get(k) for k in ("stage_info", "area_info", "response"))
        if (not all(isinstance(obj, dict) for obj in (stage, area, response))
                or set(response) != STORY_FIELDS or not all(is_client_int(v) for v in response.values())
                or not is_client_int(response["advPartId"], 1)
                or not is_client_int(stage.get("stage_id"), 1) or not is_client_int(stage.get("adv_part_id"))
                or not is_client_int(area.get("area_id"), 1) or area["area_id"] != response["area_id"]
                or not isinstance(stage.get("stage_name"), str) or not isinstance(area.get("area_name"), str)
                or not is_client_int(area.get("area_consumption")) or not is_client_int(area.get("num_battle"))
                or not valid_conditions(row.get("requires")) or not valid_conditions(row.get("completion"))
                or type(row.get("home_stock")) is not bool
                or row["home_stock"] and not response["home_event_id"]):
            raise ValueError("invalid v63000 stage, area or event assignment")
        chara_ids = row.get("acquired_chara_ids", [])
        if not isinstance(chara_ids, list) or not all(is_client_int(key, 1) for key in chara_ids):
            raise ValueError("invalid story acquisition character IDs")
        part = response["advPartId"]
        key = (stage["adv_part_id"], area["area_id"])
        if part in rows or key in assignments:
            raise ValueError("duplicate story mapping")
        assignments.add(key)
        rows[part] = {**row, **response, "sequential": False}

    for group in raw["characters"]:
        if not isinstance(group, dict):
            raise ValueError("invalid story actor response")
        columns = [group.get(k) for k in ("chara_id_list", "nameList", "modelIdList", "rarityList")]
        if isinstance(columns[0], str):
            columns[0] = json.loads(columns[0])
        if not all(isinstance(c, list) and len(c) == len(columns[0]) for c in columns):
            raise ValueError("inconsistent story actor lists")
        for key, name, model, star in zip(*columns):
            if (not is_client_int(key, 1) or not isinstance(name, str) or not name.strip()
                    or not is_client_int(model) or not is_client_int(star)):
                raise ValueError("invalid story actor")
            # Captures use client indices. service.response converts back once.
            actor = dict(id=key, name=name, model_id=model + 1, star_id=star)
            if actors.setdefault(key, actor) != actor:
                raise ValueError("conflicting story actor")
    return rows, actors


def read(path):
    try:
        raw = Path(path).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}, {}
    try:
        return _parse(json.loads(raw))
    except (ValueError, RecursionError) as exc:
        raise LookupError("invalid story_v63000.json") from exc


def _sequence():
    rows = {}
    previous = []
    for event in STORY_IDS:
        name = f"物語 {event}"
        stage = dict(stage_id=event, stage_name=name, adv_part_id=event, clr_flag=0,
                     new_flag=1, cam_end_date=2147483647, event_inf=None,
                     get_item_id=0, get_item_num=0, gacha_free=0, icon_type=0,
                     used_key_type=0, used_key_num=0, minute_limit=0, only_onceday=0,
                     mode_grace=0)
        area = dict(area_id=event, area_name=name, area_consumption=0, num_battle=1,
                    gacha_free=0, clr_flag=0, new_flag=1)
        response = dict(advPartId=event, area_id=event, top_event_id=0,
                        start_event_id=event, end_event_id=0, home_event_id=0)
        rows[event] = dict(stage_info=stage, area_info=area,
                           response=response, sequential=True, requires=previous[-1:], completion=[[event, 1]],
                           home_stock=False, **response)
        previous.append([event, 1])
    return rows


SEQUENCE = _sequence()


def schedule(path):
    if not Path(path).exists():
        return SEQUENCE, {}
    return read(path)
