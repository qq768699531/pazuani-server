"""Sequential Event playback and explicit v63000 schedules."""

from dataclasses import dataclass
import json
from pathlib import Path

import database.player
import story_actors
from tutorial_catalog import STORY_FIELDS

EVENTS = ("top_event_id", "start_event_id", "end_event_id", "home_event_id")


def _number(value, low=0):
    return type(value) is int and low <= value < 2 ** 31


def _conditions(values):
    return isinstance(values, list) and all(
        isinstance(item, list) and len(item) == 2 and _number(item[0], 1)
        and _number(item[1]) and item[1] < len(EVENTS) for item in values)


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
                or set(response) != STORY_FIELDS or not all(_number(v) for v in response.values())
                or not _number(response["advPartId"], 1)
                or not _number(stage.get("stage_id"), 1) or not _number(stage.get("adv_part_id"))
                or not _number(area.get("area_id"), 1) or area["area_id"] != response["area_id"]
                or not isinstance(stage.get("stage_name"), str) or not isinstance(area.get("area_name"), str)
                or not _number(area.get("area_consumption")) or not _number(area.get("num_battle"))
                or not _conditions(row.get("requires")) or not _conditions(row.get("completion"))
                or type(row.get("home_stock")) is not bool
                or row["home_stock"] and not response["home_event_id"]):
            raise ValueError("invalid v63000 stage, area or event assignment")
        chara_ids = row.get("acquired_chara_ids", [])
        if not isinstance(chara_ids, list) or not all(_number(key, 1) for key in chara_ids):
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
            if (not _number(key, 1) or not isinstance(name, str) or not name.strip()
                    or not _number(model) or not _number(star)):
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


# Project ordering policy. Only ordinary Event scripts appear in this list.
STORY_IDS = (
    101, 102, 103, 104, 105,
    201, 202, 203, 204, 205,
    301, 302, 303, 304, 305, 306, 307, 308, 309, 310, 311, 312, 313, 314, 315, 316, 317, 318, 319,
    401, 402, 403, 404, 405,
    501, 502, 503, 504, 505, 506, 507, 508,
    601, 602, 603,
    701, 702,
    801, 802, 803, 804, 805,
    901, 902, 903, 904, 905,
    1001, 1002, 1003,
    1101, 1102, 1103, 1104, 1105, 1106,
    1201, 1202, 1203,
    1301, 1302, 1303,
    1401, 1402, 1403,
)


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


def edits(db):
    if getattr(db, "mysql", None):
        with database.core.connect(db) as conn:
            return json.loads(conn.execute("SELECT payload FROM story_edits WHERE id=1").fetchone()[0])
    definitions = getattr(db, "definitions", None)
    if definitions:
        try:
            return json.loads(Path(definitions).with_name("story_edits.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            pass
    return dict(revision=0, parts={}, actors={}, scripts={})


def apply_edits(rows, actors, changes):
    if changes["parts"]:
        rows = rows.copy()
        for key, edit in changes["parts"].items():
            part = int(key)
            if part not in rows:
                continue
            row = rows[part]
            name = edit["name"]
            updated = dict(row, requires=edit["requires"],
                           stage_info=dict(row["stage_info"], stage_name=name),
                           area_info=dict(row["area_info"], area_name=name))
            if row.get("area_param"):
                updated["area_param"] = dict(row["area_param"], area_name=name)
            rows[part] = updated
    if changes["actors"]:
        actors = actors.copy()
        for key, value in changes["actors"].items():
            role = int(key)
            source = actors.get(role) or story_actors.ACTORS.get(role)
            if source:
                actors[role] = dict(source, model_id=value["model_id"], star_id=value["star_id"])
    return rows, actors


@dataclass(frozen=True)
class StoryCatalog:
    parts: dict
    actors: dict
    edits: dict


def catalog(db):
    if getattr(db, "mysql", None):
        with database.core.connect(db) as conn:
            rows = {key: json.loads(payload) for key, payload in
                    conn.execute("SELECT part_id,payload FROM story_schedule ORDER BY position")}
            actors = {key: json.loads(payload) for key, payload in
                      conn.execute("SELECT id,payload FROM story_actors")}
            changes = json.loads(conn.execute("SELECT payload FROM story_edits WHERE id=1").fetchone()[0])
    else:
        definitions = getattr(db, "definitions", None)
        rows, actors = schedule(Path(definitions).with_name("story_v63000.json")) if definitions else ({}, {})
        changes = edits(db)
    rows, actors = apply_edits(rows, actors, changes)
    if not getattr(db, "mysql", None):
        actors = story_actors.ACTORS | actors
    # EventPlayTask only filters -1. NAME=0 has its own inline NAME_STRING.
    inline = {0: dict(name="", model_id=0, star_id=0)}
    return StoryCatalog(rows, inline | actors, changes)


def parts(db, user):
    return catalog(db).parts


def characters(db):
    return catalog(db).actors


def completed(row, played):
    return bool(row["completion"]) and all(tuple(key) in played for key in row["completion"])


def unlocked(db, user, played, rows=None):
    if not database.player.is_tutorial_complete(db, user):
        return ()
    if rows is None:
        rows = parts(db, user)
    return tuple(part for part, row in rows.items()
                 if all(tuple(key) in played for key in row["requires"]))


def acquired(db, user, data, owned, catalog):
    # INetReqAdvPartCharaGet.req writes ToJson(list) as a JSON string.
    ids = data.get("chara_id_list")
    if isinstance(ids, str):
        try:
            ids = json.loads(ids)
        except RecursionError:
            raise ValueError("invalid character list") from None
    if not isinstance(ids, list) or not all(_number(key, 1) for key in ids):
        raise ValueError("invalid character list")
    rows = parts(db, user)
    played = database.player.played_story_events(db, user)
    stages = {}
    for part in unlocked(db, user, played, rows):
        row = rows[part]
        stage = row["stage_info"]
        # The stage reward item ID does not establish a character association.
        for key in row.get("acquired_chara_ids", ()):
            stages.setdefault(key, {})[stage["stage_id"]] = stage["stage_name"]
    stage_names, chara_names = [], []
    for key in dict.fromkeys(ids):
        if key not in owned or key not in (catalog or {}) or key not in stages:
            continue
        for name in stages[key].values():
            stage_names.append(name)
            chara_names.append(catalog[key]["param"]["em_name"])
    return dict(isAdvPartGet=bool(stage_names), stageNameList=stage_names, charaNameList=chara_names)


class StoryLocked(LookupError):
    pass


def lookup(db, payload):
    part, area = payload.get("adv_part_id"), payload.get("area_id")
    if type(part) is not int:
        raise ValueError("adv_part_id must be an integer")
    if type(area) is not int:
        raise ValueError("area_id must be an integer")
    user = payload["user_id"]
    rows = parts(db, user)
    # MyPageBattle requests the stage part and area. EventPlayTask requests
    # the returned advPartId again with INetReqAdvPartData's default area.
    if area == -1:
        row = rows.get(part)
    else:
        row = next((item for item in rows.values() if item["area_id"] == area
                    and item["stage_info"]["adv_part_id"] == part), None)
    if row is None:
        if part in rows:
            raise StoryLocked("story area unavailable")
        return None
    if row["advPartId"] not in unlocked(db, user, database.player.played_story_events(db, user), rows):
        raise StoryLocked("story part unavailable")
    return {key: row[key] for key in STORY_FIELDS}
