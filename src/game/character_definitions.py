"""Explicit character, skill, effect, star and collection definitions."""

import copy
import logging
import math

from game import character_growth
from database import definitions as definition_database
from game.character_collection import has_description, is_artwork_only
from game import skill_definitions
from game import puzzle_rules
from game.domain.numeric_rules import MIN_CLIENT_INT, index_definitions, is_client_int
from game.skill_definitions import SKILLS


# `rarity_id` is the original client protocol field name for the character's
# star definition ID; the internal catalog keeps it inside the protocol `param`.
PARAM_IDENTIFIERS = frozenset((
    "em_id", "rarity_id", "named", "model_id", "em_attribute", "em_race", "em_crest",
    "em_darumadroprateid", "em_itemdroprateid", "em_shadow", "atk_effect", "book_no", "em_maxlv",
    "awake_skill_1", "awake_skill_2", "awake_skill_3", "awake_skill_change",
    "costume_change_id", "grace_slot_get_list_id",
))
PARAM_INTS = frozenset((
    "cost", "em_cnt", "em_atmini", "em_atmax", "em_remini", "em_remax",
    "em_money", "em_exp", "em_def", "atk_num", "anitama", "anitama_awake", "em_grace_max",
))
PARAM_LONGS = frozenset(("em_hpmini", "em_hpmax", "em_hpnow"))
PARAM_DOUBLES = frozenset(("em_hprate", "em_atrate", "em_rerate", "em_defrate"))
PARAM_STRINGS = frozenset(("em_name", "em_race_name"))


def values(path):
    data = definition_database.read_rules(path, "character_initial_values")
    keys = {"initial_level", "initial_experience"}
    if (not isinstance(data, dict) or set(data) != keys
            or any(not is_client_int(data[key]) for key in keys) or data["initial_level"] == 0):
        raise ValueError("invalid provisional character values")
    return data


def _parameters(source):
    required = PARAM_IDENTIFIERS | PARAM_STRINGS | {"has_description", "em_spat", *SKILLS}
    numeric = PARAM_INTS | PARAM_LONGS | PARAM_DOUBLES
    if (not isinstance(source, dict) or set(source) != required | numeric
            or any(not is_client_int(source[key], MIN_CLIENT_INT) for key in PARAM_IDENTIFIERS)
            or source["em_maxlv"] < 1
            or any(not isinstance(source[key], str) for key in PARAM_STRINGS)
            or not source["em_name"].strip() or type(source["has_description"]) is not bool):
        raise ValueError("incomplete character identity")
    param = dict(source)
    for key in PARAM_INTS | PARAM_LONGS:
        limit = 2 ** 63 if key in PARAM_LONGS else 2 ** 31
        if type(param[key]) is not int or not -limit <= param[key] < limit:
            raise ValueError("invalid provisional character attribute")
    if not 0 <= param["em_grace_max"] <= 2:
        raise ValueError("invalid grace capability")
    for key in PARAM_DOUBLES:
        if (type(param[key]) not in (int, float) or not -1e308 <= param[key] <= 1e308
                or not math.isfinite(param[key])):
            raise ValueError("invalid provisional character attribute")
        param[key] = float(param[key])
    param["em_spat"] = dict(param["em_spat"])
    for key in SKILLS:
        param[key] = dict(param[key])
    return param


def _resolve_character_skills(character_parameters, row, param, skills, indexes):
    for field, skill_id in character_parameters["skill_ids"].items():
        kind = "special" if field == "em_spat" else "skill"
        if isinstance(skill_id, dict):
            try:
                param[field] = skill_definitions.typed_parameter(skill_id, kind, indexes)
            except ValueError as error:
                raise ValueError(f"invalid character skill association: character_id={row['id']} "
                                 f"field={field}: {error}") from error
            continue
        if not is_client_int(skill_id) or skill_id not in skills:
            raise ValueError(f"character skill association unavailable: character_id={row['id']} "
                             f"field={field} skill_id={skill_id!r}")
        skill = skills[skill_id]
        if skill["kind"] != kind:
            raise ValueError(f"character skill kind mismatch: character_id={row['id']} "
                             f"field={field} skill_id={skill_id}")
        param[field] = skill["param"]


def parse(*records, indexes):
    skills = skill_definitions.parse(records[2], records[3], indexes)
    return build_catalog(records, indexes, skills)


def build_catalog(records, indexes, skills):
    # 编辑武将时只变更引用。同一事务内可复用已校验的技能库，编辑技能本身时须重新解析。
    rows, parameters, _, _, stars, collections, awakening = records
    characters = index_definitions(rows, "id", "character")
    parameters = index_definitions(parameters, "id", "character parameters")
    stars = index_definitions(stars, "star_id", "star")
    collections = index_definitions(collections, "id", "collection")
    if set(characters) != set(parameters) or set(characters) != set(collections):
        raise ValueError("incomplete character definition associations")
    catalog, numbers = {}, set()
    for row in characters.values():
        if (set(row) != {"id", "name", "model_id", "star_id", "awake_model_id", "costume_model_id"}
                or (row["costume_model_id"] is not None and
                    (not is_client_int(row["costume_model_id"]) or row["costume_model_id"] == 0))
                or any(not is_client_int(row[key]) for key in ("id", "model_id", "star_id", "awake_model_id"))
                or not isinstance(row["name"], str) or not row["name"].strip()
                or row["star_id"] not in stars):
            raise ValueError("invalid character definition")
        star = stars[row["star_id"]]
        if (set(star) != {"star_id", "star_level"} or not is_client_int(star["star_level"])
                or star["star_level"] == 0):
            raise ValueError("invalid character star definition")
        character_parameters = parameters[row["id"]]
        if (set(character_parameters) not in ({"id", "param", "skill_ids", "awake_param"},
                                              {"id", "param", "skill_ids", "awake_param", "special_override"})
                or not isinstance(character_parameters["param"], dict)
                or not isinstance(character_parameters["skill_ids"], dict)
                or set(character_parameters["skill_ids"]) != {"em_spat", *SKILLS}):
            raise ValueError("invalid character parameter definition")
        # StockChara 的换装选择属于实例。新卡从 0 开始，协议中的 -1 只用于显示。
        param = dict(character_parameters["param"], costume_change_id=0)
        if set(param) & {"em_spat", *SKILLS}:
            raise ValueError("skill definitions must be separate")
        _resolve_character_skills(character_parameters, row, param, skills, indexes)
        if "special_override" in character_parameters:
            override = character_parameters["special_override"]
            if not skill_definitions.valid_special_override(override, indexes):
                raise ValueError(f"invalid special override: character_id={row['id']}")
            param["em_spat"] = {**param["em_spat"], **override}
        puzzle_rules.project_awakening(param, awakening)
        param = _parameters(param)
        param["anitama_awake"] = 0
        character_growth.validate(param)
        param["em_spat"] = puzzle_rules.display_special(param["em_spat"], param["em_attribute"])
        # v63000 CharacterParamResponse.cost (0x2c) 与 rarity_id 独立，按定义原值返回。
        if not is_client_int(param["cost"]):
            raise ValueError("invalid character team cost")
        if (param["em_id"] != row["id"] or param["model_id"] != row["model_id"]
                or param["rarity_id"] != row["star_id"] or param["em_name"] != row["name"]):
            raise ValueError("conflicting character definition")
        collection = collections[row["id"]]
        if set(collection) != {"id", "collection_no"} or not is_client_int(collection["collection_no"]):
            raise ValueError("invalid collection number")
        if collection["collection_no"] in numbers:
            raise ValueError(f"duplicate collection number: {collection['collection_no']}")
        awake = character_parameters["awake_param"]
        awake_fields = {"hp_up", "atk_up", "rec_up", "sp_up", "lv", "cost", "sell", "awake_model_id"}
        if (not isinstance(awake, dict) or set(awake) != awake_fields | {"lv_max"}
                or any(not is_client_int(awake[field]) for field in awake_fields)
                or type(awake["lv_max"]) is not bool or awake["awake_model_id"] != row["awake_model_id"]):
            raise ValueError("invalid awake parameters")
        catalog[row["id"]] = {**row, "param": param,
                              "collection_no": collection["collection_no"],
                              "awake_param": dict(awake),
                              "star_level": star["star_level"]}
        if is_artwork_only(row["id"], row):
            catalog[row["id"]]["resource_only"] = True
        numbers.add(collection["collection_no"])
    return catalog


def load_story_character(catalog_path):
    rows = definition_database.read_story_characters(catalog_path)
    if len(rows) != 1:
        raise ValueError("invalid story character definition")
    row = rows[0]
    if (not isinstance(row, dict) or set(row) != {"id", "name", "model_id", "star_id"}
            or type(row["id"]) is not int or row["id"] != 32000
            or not isinstance(row["name"], str) or not row["name"].strip()
            or type(row["model_id"]) is not int
            or not definition_database.has_model(catalog_path, row["model_id"])
            or type(row["star_id"]) is not int or not 0 <= row["star_id"] < 2 ** 31):
        raise ValueError("invalid story character definition")
    return {row["id"]: row}


def apply_model_rules(catalog, rules):
    # 模型可能由后台重新指派。按本次目录绑定，避免沿用上一形态的觉醒等级或敌人属性。
    levels, profiles = rules
    for row in catalog.values():
        model = row["model_id"]
        if model in levels:
            row["appearance_level"] = levels[model]
        if model in profiles:
            row["battle_profile"] = profiles[model]
    return catalog


def load(path):
    if not path:
        return None
    records, indexes, rules = definition_database.read_catalog(path)
    catalog = parse(*records, indexes=indexes)
    special_effects = {row["id"]: row["param"] for row in records[3] if row["kind"] == "special"}
    placeholders = {row["id"] for row in records[2]
                    if (row["kind"], row["name"], row["description"]) in {
                        ("special", "Default special", "Default special attack."),
                        ("skill", "Default skill", "Default skill."),
                    } or (row["kind"] == "special"
                          and special_effects[row["effect_id"]]["em_geo"] == 100)}
    affected = sum(
        any(type(skill_id) is int and skill_id in placeholders
            for skill_id in row["skill_ids"].values())
        for row in records[1]
    )
    if affected:
        logging.warning("Character catalog contains known provisional skill placeholders: "
                        "characters=%d; these are not original skills or mappings. "
                        "Other entries are not verified by this check.", affected)
    return apply_model_rules(catalog, rules)


def player_parameters(row):
    param = copy.deepcopy(row["param"])
    param["has_description"] = has_description(row)
    param.update(character_growth.player_rates(param))
    return param


def stock_character(catalog, character_id, serial_no=0, *, db):
    return new_instance(catalog, character_id, serial_no, values(db))


def project_stats(unit, source):
    # 成长起点、上限和倍率必须来自同一版定义。持有实例保留等级、经验与觉醒。
    param = unit["param"]
    # 长图「売却」：觉醒不增加玉。CalcSellAnitama (0x752324) 仍会读取库存里的每级增量。
    param.update(anitama_awake=0, book_no=source["book_no"], cost=source["cost"], em_hpnow=source["em_hpnow"],
                 em_maxlv=source["em_maxlv"])
    for _, _, prefix, _ in character_growth.PAIRS:
        for suffix in ("mini", "max", "rate"):
            field = prefix + suffix
            param[field] = source[field]
    param.update(character_growth.player_rates(source))
    puzzle_rules.project_skills(unit, source)


def project_awake_model(awake, definition):
    # StockChara displays a positive model immediately. Only verified levels activate it.
    # [立绘依据](../../docs/COSTUME_EVIDENCE.md)
    level = definition.get("appearance_level")
    awake["awake_model_id"] = (definition["awake_model_id"]
                               if level is not None and awake["lv"] >= level else 0)


def new_instance(catalog, character_id, serial_no, defaults):
    if catalog is None or character_id not in catalog or "param" not in catalog[character_id]:
        raise LookupError(f"complete character definition unavailable: character_id={character_id}")
    if not is_client_int(serial_no):
        raise ValueError("invalid character serial number")
    param = player_parameters(catalog[character_id])
    # v63000 ARM64 的 AwakeParam 构造函数 (0x6D6AFC) 将三围加成清零。未觉醒的初始值应沿用零值。
    # 快捷窗 (0x75EE08) 直接计入加成，详情 (0x66A4C8) 仅在 lv > 0 或 is_restaurant 时另列加成。
    awake = copy.deepcopy(catalog[character_id]["awake_param"])
    project_awake_model(awake, catalog[character_id])
    return {
        "auto_sell_awake_ret": False, "char_id": character_id, "serial_no": serial_no,
        "lv": defaults["initial_level"], "exp": defaults["initial_experience"], "param": param,
        "awake_param": awake,
        "entry_date": 0, "new_flag": True, "favorites": 0, "awake": 0,
        "grace": [], "grace_num": 0,
        "skill": copy.deepcopy(puzzle_rules.active_skills(param, catalog[character_id]["awake_param"]["lv"])),
        "costume_change_id": param["costume_change_id"], "is_first": True,
        "isGraceSynthesis": False, "uid": param["model_id"],
    }


def resolve_names(identifiers, catalog, story_characters, starter_id):
    rows = []
    for item in identifiers:
        if item in catalog:
            rows.append(catalog[item])
        elif story_characters is not None and item in story_characters:
            row = story_characters[item]
            if item == 32000 and starter_id is not None:
                # 项目约定：教程对白沿用剧情名称，立绘跟随存档的初始武将。
                row = dict(row, model_id=catalog[starter_id]["model_id"])
            rows.append(row)
        else:
            raise LookupError(f"character catalog lookup unavailable: chara_id={item}")
    return rows
