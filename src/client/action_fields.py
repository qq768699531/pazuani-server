"""原包把部分数组和结算对象二次编码。重发校验仍使用请求原文。"""

import json


def play(action, data):
    if action == "box_gacha_reset" and data.get("vc") != "63000":
        raise ValueError("invalid version")
    if action == "evo_compo":
        key = "material_array"
    elif action in ("grace_equip", "grace_hoju_synthesis"):
        key = "grace_id_array"
    else:
        return data
    if not isinstance(data.get(key), str):
        raise ValueError("expected serialized array")
    return {**data, key: json.loads(data[key])}


def stock(action, data):
    if action in ("chara_costume_list", "exchange_anitama_chara_status"):
        return data
    if not isinstance(data.get("chara_list"), str):
        raise ValueError("expected serialized character list")
    return dict(data, chara_list=json.loads(data["chara_list"]))


def story_characters(data):
    # INetReqAdvPartCharaGet.req writes ToJson(list) as a JSON string.
    ids = data.get("chara_id_list")
    if isinstance(ids, str):
        try:
            ids = json.loads(ids)
        except RecursionError:
            raise ValueError("invalid character list") from None
    return ids


def _present_ids(raw):
    try:
        return json.loads(raw)
    except (TypeError, ValueError, RecursionError) as exc:
        raise LookupError("invalid present list") from exc


def board(action, data):
    # INetReq...GetPresent and INetReqSugorokuUserUpdate write JSON strings.
    if action in ("sugoroku_user_get_present", "quest_user_get_present"):
        return dict(data, uid_list=_present_ids(data["uid_list"]))
    if action == "sugoroku_user_update" and "friendStepItemIdList" in data:
        return dict(data, friend_steps=_present_ids(data["friendStepItemIdList"]))
    if action == "quest_user_update" and not data.get("is_warp"):
        return dict(data, greeting=_greeting(data))
    return data


def _greeting(data):
    try:
        keys = json.loads(data.get("friendStepItemIdList", "[]"))
        amounts = json.loads(data.get("friendStepItemNumList", "[]"))
    except (TypeError, ValueError, RecursionError) as exc:
        raise LookupError("invalid greeting lists") from exc
    return keys, amounts


def _clear_request(payload, result):
    # INetReqBattleClr.jsonResultData contains only area_id. Only retain
    # the six original business fields, never session or user credentials.
    fields = ("b_survival", "b_sugoroku", "sugoroku_id", "puzzle_mission_clear_num")
    if (any(type(payload.get(field)) is not int for field in fields)
            or type(payload.get("medal_boost_rate")) not in (int, float)
            or set(result) != {"area_id"}):
        return None
    return {field: payload[field] for field in (*fields, "medal_boost_rate", "btlclr_json")}


def battle(action, payload):
    if action != "battle_clr":
        return payload
    raw = payload.get("btlclr_json")
    if not isinstance(raw, str):
        raise ValueError("missing battle result")
    try:
        result = json.loads(raw)
    except RecursionError:
        raise ValueError("invalid battle result") from None
    if not isinstance(result, dict):
        raise ValueError("invalid training result")
    return dict(payload, area_id=result.get("area_id"), clear_request=_clear_request(payload, result))
