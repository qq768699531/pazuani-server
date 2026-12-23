"""Personal event standings derived from committed training clears."""


from game import battles


def _challenge(mode, clears):
    survival = mode == "survival"
    money = battles.prize(battles.difficulty(clears))
    reward = dict(em_item_type=9, em_id=0, em_level=0, em_awake=0, em_num=money, em_name=f"{money}両")
    row = dict(em_difficulty=1, em_reward_id=1, reward_data=[reward], area_name="演習場")
    if survival:
        reward.update(em_times=clears+1, em_stage_num=1)
        row.update(em_need_morale=1, em_stage_num=1, em_property="通常", stage_data=[1])
    else:
        reward.update(em_killcnt=clears+1)
        row.update(em_area_id=1, damage_rate=1.0, defeat_add=0.0)
    return {mode + "_id": 1, mode + "_text": f"演習場 クリア {clears} 回",
            "data_num": 1, mode + "_data": [row], "advPartId": 0, "advPartPlayFlag": 0}


def handle(tx, user, action, data, view, party, enemy=None):
    clears = tx.value(user, action.split("_")[0]+".wins")
    if action in ("survival", "tough_enemy"):
        return _challenge(action, clears)
    money = battles.prize(battles.difficulty(clears))
    if action == "awake_event_special":
        return dict(text00="覚醒演習", text01=f"覚醒演習クリア {clears} 回。次回 {money}両")
    if action == "awake_event":
        view.update(modelId=enemy["model_id"], charaName=enemy["em_name"], attribute=enemy["em_attribute"],
                    totalAwakeLv=sum(unit.get("awake", 0) for unit in party), incidence=100,
                    cost=1, areaId=1, areaName="覚醒演習", eventId=1, rewardName=f"{money}両",
                    nextPoint=clears+1)
        return view
    raise LookupError("unknown event")
