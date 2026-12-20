"""游戏服务及客户端兼容接口。"""

import json
import logging
import math
from pathlib import Path

import character_inventory
import gacha
import character_definitions
from database import definitions as definition_database
import home_state
import missions
import numeric_rules
import tutorial_catalog
import database
import database.core
import database.player
import database.activities
import server_clock
import wallet
import wire_protocol
import simulated_catalog
import tutorial_fixture


VERSION_PATH = "/~app03/v63000/request_app_version.php"
TEMPORARY_CREDENTIAL_PATH = "/~app03/v63000/request_temporary_credential.php"
TOKEN_CREDENTIAL_PATH = "/~app03/v63000/request_token_credential.php"
ROOT_FLAG_UPDATE_PATH = "/~app03/v63000/request_root_flag_update.php"
ASSET_UPDATE_PATH = "/~app03/v63000/request_exec_asset_update.php"
FINISH_ASSET_UPDATE_PATH = "/~app03/v63000/request_finish_asset_update.php"
TUTORIAL_PROGRESS_PATH = "/~app03/v63000/request_tutorial_progress.php"
TUTORIAL_PROGRESS_UPDATE_PATH = "/~app03/v63000/request_tutorial_progress_update.php"
TUTORIAL_TOPICS_UPDATE_PATH = "/~app03/v63000/request_update_tutorial_topics.php"
TUTORIAL_CLEAR_PATH = "/~app03/v63000/request_tutorial_clear.php"
UPDATE_DISPLAY_NAME_PATH = "/~app03/v63000/request_update_mobaname.php"
ACCOUNT_DELETE_PATH = "/~app03/v63000/request_user_account_delete.php"
ACCOUNT_DELETE_CHECK_PATH = "/~app03/v63000/request_user_account_delete_check.php"
TITLE_PARAM_PATH = "/~app03/v63000/request_title_param.php"
SAVE_CHECK_PATH = "/~app03/v63000/request_savedata_check.php"
SAVE_CREATE_PATH = "/~app03/v63000/request_savedata_create.php"
TUTORIAL_BATTLE_PATH = "/~app03/v63000/request_new_tutorial.php"
TUTORIAL_CHARACTER_PATH = "/~app03/v63000/request_tutorial_init_chara_id.php"
BATTLE_COMPO_PATH = "/~app03/v63000/request_battle_compo.php"
USER_ITEM_PATH = "/~app03/v63000/request_user_item.php"
CHARACTER_COUNT_PATH = "/~app03/v63000/request_num_stock_chara.php"
CHARACTER_STOCK_PATH = "/~app03/v63000/request_stock.php"
CHARACTER_PAGE_PATH = "/~app03/v63000/request_mypage_chara.php"
CHARACTER_MYPAGE_STOCK_PATH = "/~app03/v63000/request_mypage_chara_stockchara.php"
CHARACTER_SYNTHESIS_PATH = "/~app03/v63000/request_synth.php"
CHARACTER_AWAKE_SYNTHESIS_PATH = "/~app03/v63000/request_awake_synth.php"
CHARACTER_GRACE_SYNTHESIS_PATH = "/~app03/v63000/request_grace_synth.php"
CHARACTER_STATUS_PATH = "/~app03/v63000/request_chara_status.php"
CHARACTER_DESCRIPTION_PATH = "/~app03/v63000/request_chara_description.php"
CHARACTER_COLLECTION_PATH = "/~app03/v63000/request_dukan.php"
CHARACTER_SETTING_GET_PATH = "/~app03/v63000/request_user_stock_chara_setting_get.php"
CHARACTER_SETTING_UPDATE_PATH = "/~app03/v63000/request_user_stock_chara_setting_update.php"
GACHA_PARAM_PATH = "/~app03/v63000/request_gacha_param2.php"
FRIEND_GACHA_PATH = "/~app03/v63000/request_friend_gacha.php"
ITEM_PARAM_PATH = "/~app03/v63000/request_item_param.php"
LOGIN_BONUS_PATH = "/~app03/v63000/request_loginbonus_itemget.php"
GIFT_PARAM_LIST_PATH = "/~app03/v63000/request_gift_param_list.php"
SUPPORT_NOTICE_PATH = "/~app03/v63000/request_support_notice.php"
OPTION_GET_PATH = "/~app03/v63000/request_option_get.php"
OPTION_SET_PATH = "/~app03/v63000/request_option_set.php"
REMOTE_GET_PATH = "/~app03/v63000/request_remote_get.php"
REMOTE_SET_PATH = "/~app03/v63000/request_remote_set.php"
RESTAURANT_HOME_PATH = "/~app03/v63000/request_restaurant_home.php"
RESTAURANT_EXIT_PATH = "/~app03/v63000/request_restaurant_exit.php"
RESTAURANT_DETAIL_PATH = "/~app03/v63000/request_restaurant.php"
RESTAURANT_GIVE_PATH = "/~app03/v63000/request_restaurant_give.php"
MAIL_NUM_PATH = "/~app03/v63000/request_mail_num.php"
MAIL_LIST_PATH = "/~app03/v63000/request_mail_list.php"
MAIL_OPEN_PATH = "/~app03/v63000/request_mail_open.php"
MAIL_ALL_OPEN_PATH = "/~app03/v63000/request_mail_all_open.php"
MONEY_PATH = "/~app03/v63000/request_update_money.php"
CREATE_BILL_ITEM_PATH = "/~app03/v63000/create_bill_item.php"
EVO_STOCK_PATH = "/~app03/v63000/request_evo_item_stock.php"
EVO_SELL_PATH = "/~app03/v63000/request_sell_evo_item.php"
MISSION_BATTLE_PATH = "/~app03/v63000/request_mission_update_battle_param.php"
USE_BP_PATH = "/~app03/v63000/request_useBp.php"
BIG_BOSS_RESULT_PATH = "/~app03/v63000/request_bigboss_result.php"
SAVE_INITIALIZE_PATH = "/~app03/v63000/request_init_savedata.php"
MY_PAGE_PATH = "/~app03/v63000/request_mypage.php"
MY_PAGE_STAGE_PATH = "/~app03/v63000/request_mypage_stage.php"
USE_STAMINA_PATH = "/~app03/v63000/request_useStamina.php"
HOME_PARAM_PATH = "/~app03/v63000/request_home_param.php"
MY_FRIENDS_PATH = "/~app03/v63000/request_my_friend_data.php"
FRIEND_TOP_PATH = "/~app03/v63000/request_friend_top.php"
EQUIP_DATA_PATH = "/~app03/v63000/request_equip_data.php"
EQUIP_SAVE_PATH = "/~app03/v63000/request_equip.php"
CHARA_BOOST_PATH = "/~app03/v63000/request_chara_boost_data.php"
CHARA_LEVEL_PATH = "/~app03/v63000/request_lvup_param.php"
ADV_PART_PATH = "/~app03/v63000/request_adv_part_data.php"
ADV_STOCK_HOME_PATH = "/~app03/v63000/request_adv_part_all_user_stock_home.php"
ADV_PRESENT_LIST_PATH = "/~app03/v63000/request_adv_part_present_item_list.php"
ADV_PRESENT_CLAIM_PATH = "/~app03/v63000/request_adv_part_present_item_user_add.php"
ADV_PLAY_FLAG_PATH = "/~app03/v63000/request_set_adv_part_play_flag.php"
CHARACTER_LIST_PATH = "/~app03/v63000/request_chara_name_model_id_list.php"
TEST_SESSION_ID = "pazuani-local-session-1"
# 进度枚举及标题分支来自客户端；状态转换为测试规则。
TUTORIAL_START = 0
TUTORIAL_CLEAR = database.core.TUTORIAL_CLEAR
TITLE_FIRST_PLAY = 0
TITLE_OPEN_HOME = 1
TITLE_RESUME_TUTORIAL = 2
IMPLEMENTED_POST_PATHS = frozenset({
    *simulated_catalog.PATHS,
    TUTORIAL_CHARACTER_PATH,
    TOKEN_CREDENTIAL_PATH,
    ROOT_FLAG_UPDATE_PATH,
    ASSET_UPDATE_PATH,
    FINISH_ASSET_UPDATE_PATH,
    TUTORIAL_PROGRESS_PATH,
    TUTORIAL_PROGRESS_UPDATE_PATH,
    TUTORIAL_TOPICS_UPDATE_PATH,
    TUTORIAL_CLEAR_PATH,
    UPDATE_DISPLAY_NAME_PATH,
    ACCOUNT_DELETE_PATH,
    ACCOUNT_DELETE_CHECK_PATH,
    TITLE_PARAM_PATH,
    SAVE_CHECK_PATH,
    SAVE_CREATE_PATH,
    TUTORIAL_BATTLE_PATH,
    BATTLE_COMPO_PATH,
    USER_ITEM_PATH,
    CHARACTER_COUNT_PATH,
    CHARACTER_STOCK_PATH,
    CHARACTER_PAGE_PATH,
    CHARACTER_MYPAGE_STOCK_PATH,
    CHARACTER_SYNTHESIS_PATH,
    CHARACTER_AWAKE_SYNTHESIS_PATH,
    CHARACTER_GRACE_SYNTHESIS_PATH,
    CHARACTER_STATUS_PATH,
    CHARACTER_DESCRIPTION_PATH,
    CHARACTER_COLLECTION_PATH,
    CHARACTER_SETTING_GET_PATH,
    CHARACTER_SETTING_UPDATE_PATH,
    GACHA_PARAM_PATH,
    FRIEND_GACHA_PATH,
    ITEM_PARAM_PATH,
    LOGIN_BONUS_PATH,
    GIFT_PARAM_LIST_PATH,
    SUPPORT_NOTICE_PATH,
    OPTION_GET_PATH,
    OPTION_SET_PATH,
    REMOTE_GET_PATH,
    REMOTE_SET_PATH,
    RESTAURANT_HOME_PATH,
    RESTAURANT_EXIT_PATH,
    RESTAURANT_DETAIL_PATH,
    RESTAURANT_GIVE_PATH,
    MAIL_NUM_PATH,
    MAIL_LIST_PATH,
    MAIL_OPEN_PATH,
    MAIL_ALL_OPEN_PATH,
    MONEY_PATH,
    CREATE_BILL_ITEM_PATH,
    EVO_STOCK_PATH,
    EVO_SELL_PATH,
    MISSION_BATTLE_PATH,
    USE_BP_PATH,
    BIG_BOSS_RESULT_PATH,
    SAVE_INITIALIZE_PATH,
    MY_PAGE_PATH,
    MY_PAGE_STAGE_PATH,
    HOME_PARAM_PATH,
    MY_FRIENDS_PATH,
    FRIEND_TOP_PATH,
    EQUIP_DATA_PATH,
    EQUIP_SAVE_PATH,
    CHARA_BOOST_PATH,
    CHARA_LEVEL_PATH,
    ADV_PART_PATH,
    ADV_STOCK_HOME_PATH,
    ADV_PRESENT_LIST_PATH,
    ADV_PRESENT_CLAIM_PATH,
    ADV_PLAY_FLAG_PATH,
    CHARACTER_LIST_PATH,
})


REQUEST_PATHS = IMPLEMENTED_POST_PATHS | {VERSION_PATH, TEMPORARY_CREDENTIAL_PATH}


def load_config(cipher_path=None, signature_path=None, version=None):
    values = (cipher_path, signature_path, version)
    if not any(values):
        return None
    if not all(values):
        raise ValueError("all original service settings are required")
    cipher_key = Path(cipher_path).read_bytes()
    signature_key = Path(signature_path).read_bytes()
    if not cipher_key or not signature_key:
        raise ValueError("original service keys must not be empty")
    version = int(version)
    if not 1 <= version <= 2147483647:
        raise ValueError("invalid original app version")
    return cipher_key, signature_key, version


def load_character_catalog(path):
    if not path:
        return None
    return character_definitions.load(path)


def load_story_character(catalog_path=character_definitions.DEFAULT_CATALOG):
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


def character_list(payload, catalog, allow_sample_defaults=False, story_characters=None,
                   *, starter_id=None):
    value = payload.get("chara_id_list")
    if not isinstance(value, str):
        raise ValueError("invalid character identifiers")
    try:
        identifiers = json.loads(value)
    except RecursionError:
        raise ValueError("invalid character identifiers") from None
    if (not isinstance(identifiers, list)
            or any(type(item) is not int or not -(2 ** 31) <= item < 2 ** 31
                   for item in identifiers)):
        raise ValueError("invalid character identifiers")
    if catalog is None:
        return None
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
    return {
        "nameList": [row["name"] for row in rows],
        "modelIdList": [row["model_id"] for row in rows],
        # Original client protocol key; values are star definition IDs.
        "rarityList": [row["star_id"] for row in rows],
    }


_MODEL_FIELDS = frozenset(("model_id", "iImageNo", "modelID", "m_modelID", "modelId",
                           "leaderModelID", "chara_model_id", "awake_model_id"))


def _model_index(resource):
    # Common.Utility.GetSCharaFilePath and GetLCharaFilePath both add one.
    return resource - 1 if type(resource) is int and resource > 0 else resource


def _client_models(value):
    """Convert only at the APK boundary. Saves, cached draws and admin use file numbers."""
    if isinstance(value, list):
        return [_client_models(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for field, item in value.items():
        if field in _MODEL_FIELDS:
            result[field] = _model_index(item)
        elif field in ("modelIdList", "evoCharaModelIdList") and isinstance(item, list):
            result[field] = [_model_index(model) for model in item]
        elif field == "costume_change_id":
            # StockChara.getModelId treats even zero as an explicit costume.
            result[field] = _model_index(item) if item else -1
        elif isinstance(item, (dict, list)):
            result[field] = _client_models(item)
        else:
            result[field] = item
    if "char_id" in value and "param" in value and "serial_no" in value:
        result.setdefault("costume_change_id", -1)
    return result


def response(config, data, *, response_id=0, description=""):
    cipher_key, signature_key, _ = config
    header = json.dumps({"id": response_id, "statusCode": 200, "description": description,
                         "bCompress": False}, separators=(",", ":"))
    body = "" if data is None else json.dumps(_client_models(data), ensure_ascii=True, separators=(",", ":"))
    return wire_protocol.encode_response(header, body, cipher_key, signature_key).encode("ascii")


def version_response(config):
    return response(config, {"app_version": config[2]})


def tutorial_battle(db, payload, catalog=None):
    user_id = payload.get("user_id")
    if (not all(isinstance(payload.get(name), str) and payload[name]
                for name in ("session_id", "user_id", "device_id"))
            or len(user_id.encode("utf-8")) > 256 or type(payload.get("cam_mode")) is not bool):
        raise ValueError("invalid tutorial battle request")
    character_id = database.player.tutorial_character(db, user_id)
    if character_id is None:
        return None
    character = character_definitions.stock_character(catalog, character_id, db=db)
    battle = tutorial_fixture.build_tutorial_battle(character_id)
    battle["friendChara"] = character
    slot = battle["battleSeq"]["battle_sequence"][0]["slot_array"][0]
    candidates = sorted(key for key in gacha.pool_ids(catalog) if key != character_id)
    enemy = candidates[character_id % len(candidates)] if candidates else character_id
    slot["chara_id"] = enemy
    slot["param"] = catalog[enemy]["param"].copy()
    slot["lv"] = character["lv"]
    slot["em_startcnt"] = max(1, slot["param"]["em_cnt"])
    return battle


def tutorial_character(db, payload):
    user_id = payload.get("user_id")
    if (not all(isinstance(payload.get(name), str) and payload[name]
                for name in ("session_id", "user_id", "device_id"))
            or len(user_id.encode("utf-8")) > 256):
        raise ValueError("invalid tutorial home request")
    return database.player.tutorial_character(db, user_id)


def tutorial_replay(payload, catalog, tutorials, *, db=None):
    parse_user_id(payload)
    character_id = tutorial_catalog.character(tutorials, payload.get("select_chara_no"))
    character = character_definitions.stock_character(catalog, character_id, db=db)
    return {"stockCharaList": [character], "firstTeamList": [character_id]}


def tutorial_story(db, payload, tutorials):
    user_id = parse_user_id(payload)
    if type(payload.get("adv_part_id")) is not int:
        raise ValueError("adv_part_id must be an integer")
    if type(payload.get("area_id")) is not int:
        raise ValueError("area_id must be an integer")
    selection = database.player.starter_selection(db, user_id)
    if selection is None:
        raise LookupError("persisted tutorial starter selection unavailable")
    return tutorial_catalog.story(tutorials, selection, payload["adv_part_id"], payload["area_id"])


def supported_character(db, payload):
    return database.player.supported_character(db, parse_user_id(payload))


def prepare_starter_inventory(db, user_id, character_id, catalog, allow_defaults):
    if character_inventory.starter_inventory_initialized(db, user_id):
        return True
    # Reads must not grant a character, including for old, unmigrated saves.
    return False


def parse_user_id(payload):
    user_id = payload.get("user_id")
    if (not all(isinstance(payload.get(name), str) and payload[name]
                for name in ("session_id", "user_id", "device_id"))
            or len(user_id.encode("utf-8")) > 256):
        raise ValueError("invalid test request")
    return user_id


def character_setting_request(payload, catalog, *, update=False):
    user_id = parse_user_id(payload)
    character_id = payload.get("em_id")
    if type(character_id) is not int or not 0 <= character_id < 2 ** 31:
        raise ValueError("invalid character id")
    if catalog is None:
        raise LookupError("character catalog unavailable")
    if character_id not in catalog:
        raise LookupError("character definition unavailable")
    if update:
        if any(type(payload.get(key)) is not bool for key in ("auto_sell", "auto_awake")):
            raise ValueError("invalid character settings")
        if payload["auto_sell"] and payload["auto_awake"]:
            raise ValueError("conflicting character settings")
        return user_id, character_id, payload["auto_sell"], payload["auto_awake"]
    serial_no = payload.get("serial_no")
    if type(serial_no) is not int or not 0 <= serial_no < 2 ** 31:
        raise ValueError("invalid character serial")
    return user_id, character_id, serial_no


def saved_items(db, payload):
    user_id = parse_user_id(payload)
    rows = database.player.items(db, user_id)
    if rows is None:
        return None
    return {"user_items": [
        {"item_id": item_id, "num": num, "param": {
            "use_item_id": use_item_id, "name": name, "txt": txt,
            "ctgry_id": ctgry_id, "icon_id": icon_id,
        }}
        for item_id, num, use_item_id, name, txt, ctgry_id, icon_id in rows
    ]}


def item_parameters(db, payload):
    user_id = parse_user_id(payload)
    item_id = payload.get("itm_id")
    if type(item_id) is not int or not -(2 ** 31) <= item_id < 2 ** 31:
        raise ValueError("invalid item identifier")
    row = database.player.item_parameters(db, user_id, item_id)
    if row is None:
        return None
    if row[0] is None:
        if item_id != tutorial_fixture.TUTORIAL_ITEM_ID:
            raise LookupError("item data unavailable")
        logging.warning("Tutorial item parameters use synthetic test data")
        return {"item_param": tutorial_fixture.TUTORIAL_ITEM_PARAMETERS}
    use_item_id, name, txt, ctgry_id, icon_id = row
    return {"item_param": {
        "use_item_id": use_item_id, "name": name, "txt": txt,
        "ctgry_id": ctgry_id, "icon_id": icon_id,
    }}


def login_bonus(db, payload):
    user_id = parse_user_id(payload)
    mode = payload.get("rmode")
    if type(mode) is not int or mode not in (0, 1):
        raise ValueError("invalid test request")
    if database.player.supported_character(db, user_id) is None:
        return None
    amounts = [100, 150, 200, 250, 300, 500]
    with database.activities.transaction(db) as tx:
        now = server_clock.unix_seconds()
        day, elapsed = divmod(now, 86400)
        if mode == 0:
            tx.put(user_id, "login.last", now)
        total = tx.value(user_id, "login.total")
        claim = mode == 0 and tx.value(user_id, "login.day", -1) < day
        reward = None
        if claim:
            amount = amounts[total % len(amounts)]
            wallet.change(tx, user_id, money=amount)
            tx.put(user_id, "login.day", day)
            total = tx.add(user_id, "login.total", 1)
            reward = dict(itemType=9, itemIconNo=0, itemGetNum=amount,
                          commonVar00=0, szItemName="両")
        return dict(usedSheetNo=0 if mode or claim else -1,
                    iconList=[0] * len(amounts), iconNum=amounts,
                    countLogin=(total-1) % len(amounts)+1 if total else 0,
                    countLoginTotal=total, getItemLogin=reward,
                    getItemTotalLogin=None, nextDaySec=86400-elapsed)


def welcome_gifts(db, user):
    gifts = []
    with database.activities.transaction(db) as tx:
        if not tx.value(user, "welcome"):
            balance = wallet.change(tx, user, money=500)
            tx.put(user, "welcome", 1)
            gifts.append(dict(title="開始記念", msg="500両を獲得しました", money=500,
                              moneyNow=balance["money"], friendpoints=0,
                              friendpointsNow=tx.value(user, "friend"), anitama=0))
    return dict(allGiftList=gifts, inviteGiftList=[], mobaFriendGiftList=[],
                startPlayGiftList=[], comebackGiftList=[], preEntry=False)


def mail_count(db, payload):
    count = database.player.unopened_mail_count(db, parse_user_id(payload))
    return {"notOpenNum": count} if count is not None else None


def record_tutorial_mission_battle(db, payload):
    user_id = parse_user_id(payload)
    counters = (
        "max_chain_num", "sp_attack_num", "enemy_dead_num",
        "delete_block_fire_num", "delete_block_ice_num", "delete_block_storm_num",
        "delete_block_holy_num", "delete_block_magic_num", "delete_block_life_num",
    )
    if any(type(payload.get(key)) is not int or not 0 <= payload[key] < 2 ** 31
           for key in counters):
        raise ValueError("invalid mission battle counters")
    enemies = payload.get("defeat_enemy_array")
    if (not isinstance(enemies, list)
            or any(type(value) is not int or not -(2 ** 31) <= value < 2 ** 31
                   for value in enemies)):
        raise ValueError("invalid mission battle enemies")
    data = {key: payload[key] for key in counters}
    data["defeat_enemy_array"] = enemies
    if database.player.is_tutorial_complete(db, user_id):
        return missions.report(db, user_id, data)
    return database.player.record_tutorial_mission_battle(db, user_id, data)


def boss_result(db, payload):
    character_id = tutorial_character(db, payload)
    if character_id is None:
        return None
    damage = payload.get("damage")
    rate = payload.get("medal_boost_rate")
    if (type(damage) is not int or not 0 <= damage < 2 ** 63
            or type(rate) not in (int, float) or not 0 <= rate <= 3.4028235e38
            or not math.isfinite(rate)):
        raise ValueError("invalid tutorial result")
    bp = home_state.record_tutorial_boss_result(db, payload["user_id"], damage, rate)
    if bp is None:
        return None
    return tutorial_fixture.build_tutorial_boss_result(damage, bp, character_id)


def record_tutorial_story_played(db, payload):
    user_id = payload.get("user_id")
    if (not all(isinstance(payload.get(name), str) and payload[name]
                for name in ("session_id", "user_id", "device_id"))
            or len(user_id.encode("utf-8")) > 256):
        raise ValueError("invalid tutorial request")
    return database.player.record_story_played(db, user_id, payload["adv_part_id"],
                                            payload["event_type"])


def save_request(db, path, payload, catalog=None, tutorials=None):
    user_id = payload.get("user_id")
    if not isinstance(user_id, str) or not user_id or len(user_id.encode("utf-8")) > 256:
        raise ValueError("invalid user identifier")
    if path == SAVE_CREATE_PATH:
        character_id = payload.get("character_id")
        invite_code = payload.get("inviteCode")
        if (type(character_id) is not int or not -(2 ** 31) <= character_id < 2 ** 31
                or not isinstance(invite_code, str)):
            raise ValueError("invalid save request")
        selection = character_id
        character_id = tutorial_catalog.character(tutorials, selection)
        character_inventory.acquire_starter(db, user_id, selection, character_id, catalog)
        return {}
    return {"result": 1 if database.player.save_exists(db, user_id) else 0}
