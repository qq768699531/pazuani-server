"""Post-battle reports and the archived mission sheet."""
import database.activities

GOALS = (
    ("max_chain_num", "連鎖", 3), ("sp_attack_num", "必殺技", 1), ("enemy_dead_num", "敵撃破", 1),
    *((f"delete_block_{color}_num", name + "の珠", 5)
      for color, name in zip(("fire", "ice", "storm", "holy", "magic", "life"), "火氷嵐聖魔命")),
)
LINES = ((0,1,2), (3,4,5), (6,7,8), (0,3,6), (1,4,7), (2,5,8), (0,4,8), (2,4,6))


def report(db, user, data):
    # INetReqMissionUpdateBattleParam sends counters without a battle or area ID.
    with database.activities.transaction(db) as tx:
        receipt = tx.snapshot(user, "battle.mission")
        if not receipt:
            return False
        if "report" in receipt:
            return receipt["report"] == data
        tx.store(user, "battle.mission", dict(receipt, report=data))
        return True


def sheet(tx, user):
    common = dict(user_id=tx.public_id(user), em_difficulty=1)
    cells = []
    for index, (key, name, quota) in enumerate(GOALS):
        value = tx.value(user, key)
        cells.append(dict(common, em_pos_no=index, em_mission_id=index+1, em_mission_type=index+1,
                          em_mission_value=value, em_mission_quota=quota, em_mission_clear=int(value >= quota),
                          em_mission_reward=int(value >= quota), em_mission_title=name,
                          em_mission_explain=f"演習場で{name} {quota}", em_mission_remain=f"{value}/{quota}"))
    lines = [int(all(cells[i]["em_mission_clear"] for i in line)) for line in LINES]
    total = sum(lines)
    info = dict(common, em_special_mission_id=1, em_new_sheet=int(not tx.value(user, "sheet_seen")),
                em_mission_line_status=lines, em_mission_line=total, em_mission_complete=int(total == 8),
                em_mission_complete_num=int(total == 8), em_reward_mission_name="演習任務",
                em_reward_complete_chara_id=0, em_start_date=1, em_end_date=2147483647)
    for key, threshold in (("line1", 1), ("line3", 3), ("line5", 5), ("complete", 8)):
        info["em_reward_" + key] = int(total >= threshold)
        info["em_reward_" + key + "_name"] = f"友情ポイント 累計{threshold * 20}"
    return {"m_user_data": [info], "m_user_mission_data": cells}
