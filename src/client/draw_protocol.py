"""v63000 抽取请求与结果。"""

from game import gacha


def request(payload):
    group, use, num, app_time = (payload.get(k) for k in ("gacha_id", "use_item", "num", "app_time"))
    if (any(type(v) is not int for v in (group, use, num, app_time))
            or not -1 <= app_time < 2**31
            or ("local_request_id" in payload and not isinstance(payload["local_request_id"], str))):
        raise ValueError("invalid gacha request")
    if group == 1 and use == 0 and app_time == -1 and num in (1, 10):
        mode, count = "friend", num
    elif group in gacha.BILL_TABS and use == 1:
        mode, count, ticket = gacha.BILL_TABS[group]
        if not ticket or num not in (1, count):
            raise ValueError("invalid ticket request")
    else:
        raise ValueError("invalid gacha request")
    return mode, count


def validate_stepup(data, *, use_item):
    group, real = data.get("gacha_id"), data.get("real_gacha_id")
    if type(group) is not int or type(real) is not int or group != real or not 1 <= group < 2**31:
        raise LookupError("unknown step-up pool")
    if data.get("isUseItem") is not use_item or data.get("select_stepup") is not True:
        raise LookupError("inconsistent step-up request")


def response(draw):
    units, target = draw.units, draw.target
    if target is not None:
        return dict(get_chara=units[0], first_flag=units[0]["is_first"], boss_get=units[0]["char_id"] == target)
    # v63000 GachaBase.getResultChara indexes every non-null daruma_type
    # alongside chara_array. Null selects the default type for every draw.
    result = {"chara_array": units, "first_flag": [int(unit["is_first"]) for unit in units],
              "getItemParam": None, "getItemNum": 0, "daruma_type": None, "contents_array": []}
    # StepUpGacha.getResultItem 0x58A674 requires a list. getItem
    # 0x58613C then indexes element zero. An empty list crashes the UI.
    if draw.bonus is not None:
        return dict(gacha_result=result, item_list=[draw.bonus], add_money=0, add_anitama=0, elected=True)
    return result
