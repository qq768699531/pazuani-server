"""Explicit tutorial selection and story mappings; no inferred original mapping."""

import copy

from database import definitions as definition_database
STORY_FIELDS = frozenset((
    "top_event_id", "start_event_id", "end_event_id", "home_event_id", "area_id", "advPartId",
))


class StoryUnavailable(LookupError):
    def __init__(self, selection, adv_part_id, area_id):
        super().__init__("tutorial story mapping unavailable")
        self.selection = selection
        self.adv_part_id = adv_part_id
        self.area_id = area_id


def load(path, characters):
    return parse(definition_database.read_tutorials(path), characters)


def save(path, rows, characters):
    parse(rows, characters)
    definition_database.save_tutorials(path, rows)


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


def battle_response(friend, enemy_id, enemy_param):
    """用户指定的单波教程配置，响应字段见 v63000 NewTutorialResponse。"""
    rates = {f"block_{color}_reat": 1.0 for color in (
        "red", "blue", "green", "yellow", "purple", "pink"
    )}
    return {
        "battleSeq": {
            "battle_sequence": [{
                "slot_array": [{
                    "chara_id": enemy_id,
                    "lv": friend["lv"],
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
            }],
            "block_y": [{"block_x": [(x + 2 * y) % 6 for x in range(6)]}
                        for y in range(5)],
            "use_block_flags": {f"use_{color}": True for color in (
                "red", "blue", "green", "yellow", "purple", "pink"
            )},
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
            "battle_array": [{"area_id": 1, "bg_id": 1}],
        },
        "chara_id": friend["char_id"],
        "friendChara": friend,
    }
