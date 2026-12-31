"""原版编队画面，来源及不能按编号直接导入的原因见 docs/VIDEO_923.md。"""

import csv
from pathlib import Path


def observations():
    with Path(__file__).with_suffix(".csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            yield int(row["model"]), int(row["cost"]), int(row["level"]), int(row["special"] or 0)


def initialize(data):
    keys = {model: key for key, model, *_ in data["character_models"]["rows"]}
    table = data["character_parameters"]
    params = {row[0]: row for row in table["rows"]}
    links = {row[0]: row for row in data["character_skills"]["rows"]}
    column = table["columns"].index
    for model, cost, level, special in observations():
        key = keys[model]
        row = params[key]
        row[column("cost")] = cost
        # 编队当前等级只能证明下界。
        row[column("em_maxlv")] = max(level, row[column("em_maxlv")])
        if special:
            links[key][1] = special

    key = keys[9140]
    for field, value in zip(("em_hpmax", "em_atmax", "em_remax"), (3346, 3723, 1442)):
        params[key][column(field)] = value
    skills = data["skills"]["rows"]
    effects = data["skill_effects"]["rows"]
    rules = data["awakening_rules"]["rows"]
    stages = [row for row in rules if row[:2] == ["book", 6335]]
    ability = "黒たぬき寄せ盃LV"
    if [(slot, name) for _, _, slot, name, _ in stages] != [(i, ability + str(i)) for i in (1, 2, 3)]:
        raise ValueError("unexpected awakening stages for video No.6335")
    skills.append([2289, "反撃の名人LV5", "攻撃を受けると高確率で全体攻撃をすることがある（極）", 2289])
    # 沿用同类型技能的协议字段，录像未给出触发概率。
    effects.append([2289, 38, *([0] * 16)])
    for _, _, slot, name, threshold in stages:
        identifier = 2289 + slot
        description = "黒たぬきに出会いやすくなる" + ("（大）" if slot == 3 else "。")
        skills.append([identifier, name, description, identifier])
        effects.append([identifier, 41, *([0] * 16)])
        rules.append(["model", 9140, slot, name, threshold])
    links[key][2:] = [2289, 2290, 2291, 2292]
