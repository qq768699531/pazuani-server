"""Sequential Event playback and explicit v63000 schedules."""

# [原包剧情证据](../../docs/evidence/EVENT_SCRIPTS.md) 中相同台词可能对应并行结局。
# 目录顺序与演员出现均不能单独推出解锁条件。

from dataclasses import dataclass

from database import core, story_store
from game import player, tutorial_catalog
from game.domain.numeric_rules import is_client_int
from game.tutorial_catalog import STORY_FIELDS

EVENTS = ("top_event_id", "start_event_id", "end_event_id", "home_event_id")


def valid_conditions(values):
    return isinstance(values, list) and all(
        isinstance(item, list) and len(item) == 2 and is_client_int(item[0], 1)
        and is_client_int(item[1]) and item[1] < len(EVENTS) for item in values)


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
            source = actors.get(role)
            if source:
                actors[role] = dict(source, model_id=value["model_id"], star_id=value["star_id"])
    return rows, actors


@dataclass(frozen=True)
class StoryCatalog:
    parts: dict
    actors: dict
    edits: dict


def catalog(db):
    rows, actors, changes = story_store.snapshot(db)
    rows, actors = apply_edits(rows, actors, changes)
    # EventPlayTask only filters -1. NAME=0 has its own inline NAME_STRING.
    inline = {0: dict(name="", model_id=0, star_id=0)}
    return StoryCatalog(rows, inline | actors, changes)


def parts(db):
    return catalog(db).parts


def characters(db):
    return catalog(db).actors


def completed(row, played):
    return bool(row["completion"]) and all(tuple(key) in played for key in row["completion"])


def unlocked(db, user, played, rows=None):
    if not player.is_tutorial_complete(db, user):
        return ()
    if rows is None:
        rows = parts(db)
    return tuple(part for part, row in rows.items()
                 if all(tuple(key) in played for key in row["requires"]))


def event_available(db, tutorials, user_id, part, event_type, *, gifts=False):
    def matches(response):
        # v63000 sends m_eventId for both present routes and m_eventKind for play flags.
        if gifts:
            return any(response[field] == event_type for field in EVENTS)
        return response[EVENTS[event_type]] > 0

    if gifts and event_type <= 0:
        return False
    rows = parts(db)
    if part in rows:
        played = set(player.played_story_events(db, user_id))
        return matches(rows[part]) and part in unlocked(db, user_id, played, rows)
    # A configured reward cannot unlock a missing event or another starter's script.
    selection = player.starter_selection(db, user_id)
    if selection is None:
        raise LookupError("persisted tutorial starter selection unavailable")
    tutorial_catalog.character(tutorials, selection)
    return any(story["adv_part_id"] == part and matches(story["response"])
               for story in tutorials[selection]["stories"])


def acquired(db, user, ids, owned, catalog):
    if not isinstance(ids, list) or not all(is_client_int(key, 1) for key in ids):
        raise ValueError("invalid character list")
    rows = parts(db)
    played = player.played_story_events(db, user)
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


def lookup(db, user, part, area):
    if type(part) is not int:
        raise ValueError("adv_part_id must be an integer")
    if type(area) is not int:
        raise ValueError("area_id must be an integer")
    rows = parts(db)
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
    if row["advPartId"] not in unlocked(db, user, player.played_story_events(db, user), rows):
        raise StoryLocked("story part unavailable")
    return {key: row[key] for key in STORY_FIELDS}


def _validate_graph(rows):
    pending, done = set(), set()

    def visit(part):
        if part in pending:
            raise ValueError("前置条件存在循环依赖")
        if part in done or part not in rows:
            return
        pending.add(part)
        for parent, _ in rows[part]["requires"]:
            visit(parent)
        pending.remove(part)
        done.add(part)

    for part in rows:
        visit(part)


def save(db, snapshot, expected):
    updated, _ = apply_edits(snapshot.parts, {}, snapshot.edits)
    _validate_graph(updated)
    conflict = "剧情已被其他操作更新，请重新打开页面后编辑"
    if type(expected) is not int or expected != snapshot.edits["revision"]:
        raise ValueError(conflict)
    changes = dict(snapshot.edits, revision=expected + 1)
    with core.transaction(db) as conn:
        if story_store.update_edits(conn, changes, expected) != 1:
            raise ValueError(conflict)


def event_bundle(db, catalog, event, kind):
    from resources import events
    return events.bundle(catalog, event, kind, story_store.edits(db))


def home_stock(db, user):
    played = set(player.played_story_events(db, user))
    rows = parts(db)
    return [part for part in unlocked(db, user, played, rows)
            if rows[part]["home_stock"] and rows[part]["home_event_id"] > 0
            and (part, 3) not in played]
