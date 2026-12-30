"""Explicit tutorial selection and story mappings; no inferred original mapping."""
# 首战由教学步骤驱动。教学重播不应再次授予建档武将或首次奖励。
# [资料来源](../../docs/SOURCES.md#战斗与结算)

import copy

from database import definitions as definition_database
from game import character_definitions, character_inventory, player

STORY_FIELDS = frozenset((
    "top_event_id", "start_event_id", "end_event_id", "home_event_id", "area_id", "advPartId",
))


class StoryUnavailable(LookupError):
    def __init__(self, selection, adv_part_id, area_id):
        super().__init__("tutorial story mapping unavailable")
        self.selection = selection
        self.adv_part_id = adv_part_id
        self.area_id = area_id


def saved_selection(db, user):
    selection = player.starter_selection(db, user)
    if selection is None:
        raise LookupError("persisted tutorial starter selection unavailable")
    return selection


def story_rows(path):
    choices, stories = definition_database.read_tutorials(path)
    rows = {row.selection: dict(selection=row.selection, character_id=row.character_id, stories=[])
            for row in choices}
    for story in stories:
        if story.selection not in rows:
            raise ValueError("orphan tutorial story")
        response = dict(top_event_id=story.top_event_id, start_event_id=story.start_event_id,
                        end_event_id=story.end_event_id, home_event_id=story.home_event_id,
                        area_id=story.area_id, advPartId=story.adv_part_id)
        rows[story.selection]["stories"].append(dict(adv_part_id=story.adv_part_id, area_id=story.area_id,
                                                     response=response))
    return list(rows.values())


def load(path, characters):
    return parse(story_rows(path), characters)


def parse(rows, characters):
    if not isinstance(rows, list) or len(rows) != 3:
        raise ValueError("tutorial catalog must define selections 0, 1, 2")
    catalog = {}
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"selection", "character_id", "stories"}
                or type(row["selection"]) is not int or row["selection"] not in (0, 1, 2)
                or row["selection"] in catalog or type(row["character_id"]) is not int
                or characters is None or row["character_id"] not in characters
                or "param" not in characters[row["character_id"]]
                or not isinstance(row["stories"], list)):
            raise ValueError("invalid tutorial selection mapping")
        seen = set()
        for story in row["stories"]:
            if (not isinstance(story, dict)
                    or set(story) != {"adv_part_id", "area_id", "response"}
                    or any(type(story[key]) is not int or not -(2 ** 31) <= story[key] < 2 ** 31
                           for key in ("adv_part_id", "area_id"))
                    or not isinstance(story["response"], dict)
                    or set(story["response"]) != STORY_FIELDS
                    or any(type(value) is not int or not -(2 ** 31) <= value < 2 ** 31
                           for value in story["response"].values())
                    or story["response"]["advPartId"] != story["adv_part_id"]
                    or story["response"]["area_id"] != story["area_id"]):
                raise ValueError("invalid tutorial story mapping")
            key = story["adv_part_id"], story["area_id"]
            if key in seen:
                raise ValueError("duplicate tutorial story")
            seen.add(key)
        catalog[row["selection"]] = row
    return catalog


def character(catalog, selection):
    if type(selection) is not int or selection not in (0, 1, 2):
        raise ValueError("invalid tutorial selection")
    if catalog is None or selection not in catalog:
        raise LookupError(f"tutorial selection mapping unavailable: selection={selection}")
    return catalog[selection]["character_id"]


def story(catalog, selection, adv_part_id, area_id):
    character(catalog, selection)
    for row in catalog[selection]["stories"]:
        if row["adv_part_id"] == adv_part_id and row["area_id"] == area_id:
            return copy.deepcopy(row["response"])
    raise StoryUnavailable(selection, adv_part_id, area_id)


_COLORS = ("red", "blue", "green", "yellow", "purple", "pink")
_FIRST_BOARD = ("444000", "035343", "321304", "013530", "530500")


# https://app.famitsu.com/20130213_128457/ 图 01 为五右衛門配炎、冰、圣、魔足轻。
# 6.3.0 AssetListTutorial 预载五色足轻。按用户指定，三种初选及重播均只在出战时补缺色。
_FOOT_SOLDIERS = (21, 25, 29, 33, 37)


def fill_party(slots, catalog, defaults):
    colors = {unit["param"]["em_attribute"] for unit in slots if unit["char_id"] != -1}
    empty = (i for i, unit in enumerate(slots) if unit["char_id"] == -1)
    missing = ((color, key) for color, key in enumerate(_FOOT_SOLDIERS) if color not in colors)
    for index, (color, key) in zip(empty, missing):
        ally = character_definitions.new_instance(catalog, key, 0, defaults)
        if ally["param"]["em_attribute"] != color:
            raise LookupError(f"tutorial ally attribute mismatch: character_id={key}")
        slots[index] = ally


def replay_party(db, catalog, character_id):
    defaults = character_definitions.values(db)
    slots = [character_definitions.new_instance(catalog, character_id, 0, defaults)]
    slots.extend(character_inventory._empty_slot() for _ in range(character_inventory.FORMATION_SLOTS - 1))
    fill_party(slots, catalog, defaults)
    return slots


def first_battle(friend, selection, candidates, catalog):
    """Build the guided waves and matching previews."""
    waves, previews = [], []
    for index, counter in enumerate((4, 2, 2, 1)):
        enemy_id = candidates[(friend["char_id"] + index) % len(candidates)]
        # Use ordinary combat even on the last wave (GameDirector 0x78D6CC).
        # GameCockpit adds these enemy fields to the pause totals on defeat.
        # The guided battle grants no money or commander XP.
        stats = dict(catalog[enemy_id]["param"], em_race=1, em_cnt=counter, em_money=0, em_exp=0,
                     em_atmini=1, em_atmax=1, em_hpmini=1, em_hpmax=1, em_hpnow=1, em_def=0, atk_num=1)
        # The light enemy teaches the dark bonus. Its offset triggers
        # ReplaceTutorialPuzzle on the next march (GameCockpit 0x7B2EFC).
        if index == 2:
            stats["em_attribute"] = 3
        elif index == 3:
            # The guided cross runs before control returns to the player.
            # Killing this enemy during the lesson leaves an empty field.
            stats.update(em_attribute=(selection + 1) % 3, em_hpmini=3500, em_hpmax=3500, em_hpnow=3500)
        waves.append(_wave(enemy_id, stats, level=1))
        previews.append(dict(area_id=1, battle_id=index + 1, bg_id=1, bg_change=int(index == 2),
                             em_lv=1, target_id=enemy_id, em_nummini=1, em_nummax=1))
    board = [{"block_x": list(map(int, row))} for row in _FIRST_BOARD]
    return _response(friend, selection, waves, previews, board)


def battle_response(friend, enemy_id, enemy_param):
    """Single-wave wire structure shared by battle builders."""
    wave = _wave(enemy_id, enemy_param, level=friend["lv"])
    board = [{"block_x": [(x + 2 * y) % 6 for x in range(6)]} for y in range(5)]
    return _response(friend, friend["char_id"], [wave], [{"area_id": 1, "bg_id": 1}], board)


def _wave(enemy_id, enemy_param, *, level):
    rates = {f"block_{color}_reat": 1.0 for color in _COLORS}
    return {
        "slot_array": [{
            "chara_id": enemy_id,
            "lv": level,
            "em_startcnt": max(1, enemy_param["em_cnt"]),
            "em_serif_start": "",
            "em_serif_common": "",
            "em_serif_dead": "",
            "param": copy.deepcopy(enemy_param),
            "slot": 0,
            "boss": False,
        }],
        "tile": {"block_count_num": 1, "block_rate_array": [rates]},
        "drop_array": [],
        "drop_array_survival": [],
    }


def _response(friend, chara_id, waves, previews, board):
    return {
        "battleSeq": {
            "battle_sequence": waves,
            "block_y": board,
            "use_block_flags": {f"use_{color}": True for color in _COLORS},
            "boss_get_info": {"get_flag": False, "lv": 1, "boss_gacha_free": False},
            "atk_rate": 1.0,
            "return_key": "tutorial",
            # No puzzle missions. v63000 still indexes a non-null list during
            # battle saves and special attacks, even when the list is empty.
            "puzzle_mission": None,
            "medal_boost_rate": 1.0,
        },
        "areaParam": {
            "area_id": 1,
            "area_name": "チュートリアル",
            "battle_array": previews,
        },
        "chara_id": chara_id,
        "friendChara": friend,
    }
