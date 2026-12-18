"""Personal event standings derived from committed training clears."""
import friends
import server_clock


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
    clears = tx.training_state(user)[1]
    if action in ("survival", "tough_enemy"):
        return _challenge(action, clears)
    if action == "awake_event_special":
        return dict(text00="覚醒演習", text01=f"演習場クリア {clears} 回。友情ポイント +10 / 回")
    leader = party[0]
    param = leader["param"]
    model, attr = param["model_id"], param["em_attribute"]
    if action == "awake_event":
        view.update(modelId=model, charaName=param["em_name"], attribute=attr,
                    totalAwakeLv=sum(unit.get("awake", 0) for unit in party), incidence=100,
                    cost=1, areaId=1, areaName="演習場", eventId=1, rewardName="友情ポイント +10",
                    nextPoint=clears+1)
        return view
    number = tx.public_id(user)
    name = friends._name(tx, user)
    now = server_clock.unix_seconds()
    cycle, hits = divmod(clears, 5)
    points = clears * 10
    if action == "bigboss_top":
        view.update(num=1, rank=int(clears > 0), point=points, noEntry=False, onSeason=True,
                    e_month="01", e_day="19", e_hour="03", e_minute="14",
                    next_txt="演習場で討伐", reward_name="友情ポイント +10", next_point=points+10,
                    model_id=model, remaining_num=5-hits)
        return view
    uid = f"{number}-{cycle+1}"
    boss = dict(name=param["em_name"], lv=cycle+1, modelID=model, attributeID=attr,
                raceName=param.get("em_race_name") or "演習", hp=(5-hits)*100, hpMax=500,
                currentTime=now, escapeTime=2147483647, escaped=False, finderID=number,
                finderName=name, helpUsable=False, uniqueID=uid)
    page = data.get("page_no", 1)
    if type(page) is not int or not 0 <= page < 2**31:
        raise ValueError("invalid page")
    if action == "bigboss_list":
        return dict(bossList=[boss] if page <= 1 else [], pageNo=page, pageNum=1,
                    bossNum=1, itemNum=0)
    if data.get("uid", uid) != uid or data.get("finder_id", number) != number:
        raise LookupError("unknown boss")
    rows = [dict(user_id=number, attackerName=name, leaderModelID=model, leaderAttributeID=attr,
                 attackTotalValue=hits*100, attackNum=hits, rank=1, point=hits*10,
                 equip_array=party)] if hits and page <= 1 else []
    return dict(bossParam=boss, historys=rows, pageNo=page, pageNum=int(bool(hits)), bigbossNum=cycle+1)
