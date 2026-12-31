"""新库与已核对的武将表使用同一组拟定值。仅在导入时计算，运行时读定义。"""

from game import grace
from game.character_collection import is_artwork_only
from game.domain import training_cats


# 按同星级已记录的 COST 取代表值，保留逐卡实值。星级 1 的定义编号为 0。
# 觉醒费用按星级递增，孔数为项目拟定。原包 tutorial_msg 96–97 仅确认逐卡上限。
TEAM_COST = {0: 2, 2: 3, 3: 6, 4: 11, 5: 17, 6: 23, 7: 28}
AWAKE_COST = {0: 50, 2: 75, 3: 100, 4: 125, 5: 150, 6: 175, 7: 200}
MATERIALS = set(training_cats.PROFILES) | set(grace.FOX_IDS) | {788, 789, 790, 791}


def proposed(key, model, star, cost, awake, maximum):
    if is_artwork_only(key, {"model_id": model}):
        return cost, awake, maximum
    if not maximum and key not in MATERIALS:
        maximum = 2 if star >= 6 else 1
    return TEAM_COST[star] if cost == 100 else cost, AWAKE_COST[star] if awake == 100 else awake, maximum


def initialize(data):
    """仅处理新库。已有库的后台修改不随启动重算。"""
    models = {key: model for key, model, *_ in data["character_models"]["rows"]}
    stars = {key: star for key, name, star, _ in data["characters"]["rows"]
             if name != f"Character {key}"}
    caps = data["character_grace_capabilities"]["rows"]
    configured = dict(caps)
    table = data["character_parameters"]
    team, awake, slots = (table["columns"].index(field) for field in ("cost", "awake_cost", "em_grace_max"))
    for row in table["rows"]:
        key = row[0]
        if key not in stars:
            continue
        if configured.get(key, 0) != row[slots]:
            raise ValueError(f"inconsistent grace limit for {key}")
        row[team], row[awake], row[slots] = proposed(key, models[key], stars[key], row[team], row[awake], row[slots])
        if row[slots] and key not in configured:
            caps.append([key, row[slots]])
