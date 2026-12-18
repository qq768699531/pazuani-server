"""Personal event standings derived from committed training clears."""


def _challenge(mode, clears):
    survival = mode == "survival"
    reward = dict(em_item_type=9, em_id=0, em_level=0, em_awake=0, em_num=50, em_name="50両")
    row = dict(em_difficulty=1, em_reward_id=1, reward_data=[reward], area_name="演習場")
    if survival:
        reward.update(em_times=1, em_stage_num=1)
        row.update(em_need_morale=1, em_stage_num=1, em_property="通常", stage_data=[1])
    else:
        reward.update(em_killcnt=1)
        row.update(em_area_id=1, damage_rate=1.0, defeat_add=0.0)
    return {mode + "_id": 1, mode + "_text": f"演習場 クリア {clears} 回",
            "data_num": 1, mode + "_data": [row], "advPartId": 0, "advPartPlayFlag": 0}


def handle(tx, user, action, data, view, party):
    clears = tx.value(user, action.split("_")[0]+".wins")
    if action in ("survival", "tough_enemy"):
        return _challenge(action, clears)
    if action == "awake_event_special":
        return dict(text00="覚醒演習", text01=f"覚醒演習クリア {clears} 回。50両 / 回")
    leader = party[0]
    param = leader["param"]
    model, attr = param["model_id"], param["em_attribute"]
    if action == "awake_event":
        view.update(modelId=model, charaName=param["em_name"], attribute=attr,
                    totalAwakeLv=sum(unit.get("awake", 0) for unit in party), incidence=100,
                    cost=1, areaId=1, areaName="覚醒演習", eventId=1, rewardName="50両",
                    nextPoint=clears+1)
        return view
    raise LookupError("unknown event")
