"""Post-battle reports and the v63000 mission sheet."""
# 战后任务上报和任务表读取是独立入口。本阵隐藏按钮不能证明没有战后上报。
from datetime import datetime, timezone

from database import core, player_queries
from database.activities import Activities
from game import counters, friends, server_clock
from game.automatic_rewards import deliver_mail

GOALS = (
    ("max_chain_num", "連鎖", 3), ("sp_attack_num", "必殺技", 1), ("enemy_dead_num", "敵撃破", 1),
    *((f"delete_block_{color}_num", name + "の珠", 5)
      for color, name in zip(("fire", "ice", "storm", "holy", "magic", "life"), "火氷嵐聖魔命")),
)
LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))
# mypage_msg 777–790 specifies the thresholds and delivery by mail.
# Project policy uses the ordinary first area's 100 ryo as the unit.
REWARDS = (("line1", 1, 100), ("line3", 3, 200), ("line5", 5, 200), ("complete", 8, 300))


def _advance(tx, user, data):
    before = tx.value(user, "lines")
    values = []
    for key, _, quota in GOALS:
        old = tx.value(user, key)
        value = max(old, data[key]) if key == "max_chain_num" else old + data[key]
        values.append(counters.put(tx, user, key, min(value, quota)) == quota)
    total = sum(all(values[i] for i in line) for line in LINES)
    counters.put(tx, user, "lines", total)
    if total == before:
        return
    serial = tx.value(user, "sheet.serial", 1)
    now = datetime.fromtimestamp(server_clock.unix_seconds(), timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    for _, threshold, money in REWARDS:
        if before < threshold <= total:
            title = "任務全達成" if threshold == len(LINES) else f"{threshold}列で{money}両"
            deliver_mail(tx, user, f"mission-{serial}-{threshold}", title,
                                 f"任務達成で{money}両！", now, 0, money, 0)


def report(db, user, data):
    # INetReqMissionUpdateBattleParam sends counters without a battle or area ID.
    with core.transaction(db, Activities) as tx:
        # MyPageResult jumps over INetReqMissionUpdateBattleParam for mode 2.
        if not player_queries.tutorial_completed(tx.read_only(), user):
            return False
        receipt = tx.snapshot(user, "battle.mission")
        if not receipt:
            return False
        if "report" in receipt:
            return receipt["report"] == data
        if receipt.get("ordinary"):
            _advance(tx, user, data)
        tx.store(user, "battle.mission", dict(receipt, report=data))
        return True


def sheet(tx, user):
    common = dict(user_id=friends.public_id(tx, user), em_difficulty=1)
    serial = tx.value(user, "sheet.serial", 1)
    cells = []
    for index, (key, name, quota) in enumerate(GOALS):
        value = tx.value(user, key)
        cells.append(dict(common, em_pos_no=index, em_mission_id=(serial - 1) * len(GOALS) + index + 1,
                          em_mission_type=index + 1,
                          em_mission_value=value, em_mission_quota=quota, em_mission_clear=int(value >= quota),
                          em_mission_reward=int(tx.value(user, "seen." + key) == quota), em_mission_title=name,
                          em_mission_explain=f"合戦　{name} {quota}", em_mission_remain=f"{value}/{quota}"))
    lines = [int(all(cells[i]["em_mission_clear"] for i in line)) for line in LINES]
    total = sum(lines)
    # MyPageUIMission.checkMakeLine counts 2 as already displayed, 1 as new.
    seen = tx.value(user, "sheet.seen_lines")
    lines = [2 if done and seen & (1 << i) else done for i, done in enumerate(lines)]
    info = dict(common, em_special_mission_id=serial, em_new_sheet=int(not tx.value(user, "sheet_seen")),
                em_mission_line_status=lines, em_mission_line=total, em_mission_complete=int(total == 8),
                em_mission_complete_num=serial - 1 + int(total == 8), em_reward_mission_name="任務",
                em_reward_complete_chara_id=0, em_start_date=1, em_end_date=2147483647)
    for key, threshold, money in REWARDS:
        info["em_reward_" + key] = int(total >= threshold)
        info["em_reward_" + key + "_name"] = f"{money}両"
    return {"m_user_data": [info], "m_user_mission_data": cells}


def acknowledge(tx, user, action, data):
    """The client sends its UI state. Never accept progress or rewards from it."""
    current = sheet(tx, user)
    info = current["m_user_data"][0]
    if action == "mission_cancel_sheet":
        if (type(data.get("difficulty")) is not int or data["difficulty"] != 1
                or type(data.get("mode")) is not int or data["mode"] != 1
                or not info["em_mission_complete"]):
            raise LookupError("mission sheet still active")
        for key, _, _ in GOALS:
            counters.put(tx, user, key, 0)
            counters.put(tx, user, "seen." + key, 0)
        counters.put(tx, user, "lines", 0)
        counters.put(tx, user, "sheet_seen", 0)
        counters.put(tx, user, "sheet.seen_lines", 0)
        counters.put(tx, user, "sheet.serial", info["em_special_mission_id"] + 1)
    elif action == "mission_element_data_update":
        index = data.get("em_pos_no")
        if type(index) is not int or not 0 <= index < len(GOALS):
            raise LookupError("invalid position")
        cell = current["m_user_mission_data"][index]
        for field in ("em_difficulty", "em_mission_id", "em_mission_type", "em_mission_value",
                      "em_mission_quota", "em_mission_clear"):
            if type(data.get(field)) is not int or data[field] != cell[field]:
                raise LookupError("stale mission")
        # communicateUpdateEnd (0x59B4DC) copies clear to reward only AFTER
        # the requests finish. A retry can still carry the original zero.
        stamp = data.get("em_mission_reward")
        if type(stamp) is not int or stamp not in (0, cell["em_mission_reward"]):
            raise LookupError("invalid mission stamp")
        if cell["em_mission_clear"] and not cell["em_mission_reward"]:
            counters.put(tx, user, "seen." + GOALS[index][0], cell["em_mission_value"])
    else:
        fields = ("em_difficulty", "em_special_mission_id", "em_mission_line", "em_reward_line1",
                  "em_reward_line3", "em_reward_line5", "em_reward_complete", "em_mission_complete",
                  "em_mission_complete_num")
        expected = {key: info[key] for key in fields}
        seen = 0
        for i, state in enumerate(info["em_mission_line_status"]):
            value = data.get(f"em_mission_line_status_{i}")
            if type(value) is not int or not (value == state or state == 1 and value == 2):
                raise LookupError("invalid mission line confirmation")
            if value == 2:
                seen |= 1 << i
        if any(type(data.get(k)) is not int or data[k] != v for k, v in expected.items()):
            raise LookupError("stale mission sheet")
        counters.put(tx, user, "sheet.seen_lines", seen)
        counters.put(tx, user, "sheet_seen", 1)
    return {}
