"""新库与已核对的武将表使用同一组拟定值。仅在导入时计算，运行时读定义。"""

from collections import defaultdict
from functools import cache
from statistics import median

from game import grace
from game.character_collection import is_artwork_only
from game.domain import training_cats
from tools.character_data import character_reference as reference


# 按同星级已记录的 COST 取代表值，保留逐卡实值。星级 1 的定义编号为 0。
# 觉醒费用按星级递增，孔数为项目拟定。原包 tutorial_msg 96–97 仅确认逐卡上限。
TEAM_COST = {0: 2, 2: 3, 3: 6, 4: 11, 5: 17, 6: 23, 7: 28}
AWAKE_COST = {0: 50, 2: 75, 3: 100, 4: 125, 5: 150, 6: 175, 7: 200}
MATERIALS = set(training_cats.PROFILES) | set(grace.FOX_IDS) | {788, 789, 790, 791}


# character_sources.json FC2 双向进化记录的常见差值。闪光差值按 shiny.csv
# 同星配对中位数拟定，七星无足够配对，沿用全体常见差值 +2。
STEP = {0: 2, 2: 2, 3: 3, 4: 3, 5: 5, 6: 6}
SHINY = {0: 0, 2: 0, 3: 1, 4: 1, 5: 2, 6: 4, 7: 2}
BOUNDS = {0: (1, 2), 2: (2, 5), 3: (3, 12), 4: (5, 16), 5: (9, 20), 6: (12, 30), 7: (21, 33)}


# character_sources.json 图鉴 2387 实测魔女娲 43，其他四属性按同形态拟定。
# FC2 1419、1422 和图鉴 2794、2797 分别给出青龍 19→29、玄武 21→31。
# 朱雀、白虎沿用 +10，麒麟以四只六星神兽的中位数 20 为起点。仅用于缺值。
FAMILY_COST = {
    200015: 43, 200016: 43, 200017: 43, 200018: 43,
    1665: 30, 1669: 30, 1670: 20, 1671: 30,
}


def _family_estimate(model, star, name):
    if model not in FAMILY_COST:
        return None
    row = reference.records()[model]
    if (reference.reviewed(row) and (star is None or int(row["Rarity"]) == star)
            and (name is None or name == row["Japanese"])):
        return FAMILY_COST[model]
    return None


@cache
def _series_costs():
    groups = defaultdict(dict)
    series = {m: (row["SeriesID"], int(row["Rarity"])) for m, row in reference.records().items()
              if reference.reviewed(row)}
    for row in reference.research_data.fc2:
        model = row.get("model")
        if (model in series and row.get("stars") == series[model][1] and row.get("cost")
                and not any(row.get(k) for k in ("estimatedCost", "superseded", "conflict"))
                and not any(label in row["name"] for label in ("強化用", "覚醒用", "合成用", "売却用"))):
            groups[series[model]][model] = row["cost"]
    return {model: (key[1], int(median(groups[key].values()) + 0.5))
            for model, key in series.items() if len(groups[key]) >= 3}


def team_costs(cards, routes, names=None):
    """输入为模型到 (star_id, 原始 COST) 的映射，100 仅代表导入前缺值。"""
    series = _series_costs()
    known = {m: cost for m, (_, cost) in cards.items() if cost != 100}
    costs = dict(known)
    pairs = {m: base for m, (base, _) in reference.shiny_pairs().items()
             if m in cards and base in cards and cards[m][0] == cards[base][0]}
    edges = {(a, b) for _, a, _, sa, _, b, _, sb in routes
             if a in cards and b in cards and (cards[a][0] or 1, cards[b][0] or 1) == (sa, sb)}
    if names:
        panels = reference.research_data.panels
        for key, row in panels.items():
            child, parent = int(key), row.get("parent")
            if (parent in cards and child in cards and names[child] == row["name"]
                    and cards[child][0] == row["stars"] and str(parent) in panels
                    and names[parent] == panels[str(parent)]["name"]
                    and cards[parent][0] == panels[str(parent)]["stars"]):
                edges.add((parent, child))
    # 只沿明确的一星进化边取值。两端都有记录时用中间值，拟定值不参与统计。
    anchors = defaultdict(list)
    for a, b in edges:
        star = cards[a][0]
        if cards[b][0] != (star or 1) + 1:
            continue
        if a in known:
            anchors[b].append(known[a] + STEP[star])
        if b in known:
            anchors[a].append(known[b] - STEP[star])

    def fill(model, value):
        low, high = BOUNDS[cards[model][0]]
        costs[model] = max(low, min(high, int(value + 0.5)))

    for model, (star, cost) in cards.items():
        if cost == 100:
            estimate = _family_estimate(model, star, names[model] if names else None)
            if estimate is not None:
                costs[model] = estimate
    for model, values in anchors.items():
        if model not in costs:
            fill(model, median(values))
    for shiny, base in pairs.items():
        if base not in costs and shiny in known:
            fill(base, known[shiny] - SHINY[cards[base][0]])
    for model, (star, _) in cards.items():
        if model in costs or model in pairs:
            continue
        group = series.get(reference.SAME_FORMS.get(model, model))
        fill(model, group[1] if group and group[0] == (star or 1) else TEAM_COST[star])
    for shiny, base in pairs.items():
        if shiny in known:
            continue
        if shiny not in costs or base in known:
            fill(shiny, costs[base] + SHINY[cards[base][0]])
        # 少数已配置的普通版高于同星样本上界，不能用上界反压其闪光版。
        costs[shiny] = max(costs[base], costs[shiny])
    return costs


def proposed(key, model, star, cost, awake, maximum):
    if is_artwork_only(key, {"model_id": model}):
        return cost, awake, maximum
    if cost == 100:
        cost = TEAM_COST[star]
    if not maximum and key not in MATERIALS:
        maximum = 2 if star >= 6 else 1
    return cost, AWAKE_COST[star] if awake == 100 else awake, maximum


def initialize(data):
    """仅处理新库。已有库的后台修改不随启动重算。"""
    models = {key: model for key, model, *_ in data["character_models"]["rows"]}
    stars = {key: star for key, name, star, _ in data["characters"]["rows"]
             if name != f"Character {key}"}
    caps = data["character_grace_capabilities"]["rows"]
    configured = dict(caps)
    table = data["character_parameters"]
    team, awake, slots = (table["columns"].index(field) for field in ("cost", "awake_cost", "em_grace_max"))
    playable = {key: models[key] for key in stars if not is_artwork_only(key, {"model_id": models[key]})}
    names = {playable[k]: name for k, name, *_ in data["characters"]["rows"] if k in playable}
    costs = team_costs({playable[row[0]]: (stars[row[0]], row[team]) for row in table["rows"]
                        if row[0] in playable}, data["evolution_routes"]["rows"], names)
    for row in table["rows"]:
        key = row[0]
        # 玩家武将长图：教师进化页、小児科医觉醒页均显示 COST 20，后者合计 +2 收 1000 两。
        if models[key] in (2943, 7558):
            row[team] = 20
            if models[key] == 7558:
                row[awake] = 500
            if key in playable:
                costs[models[key]] = row[team]
        if key not in stars:
            # 种子里的占位名尚无星级，按已核过的模型资料补 COST，不改身份字段。
            if row[team] == 100 and not is_artwork_only(key, {"model_id": models[key]}):
                estimate = _family_estimate(models[key], None, None)
                if estimate is not None:
                    row[team] = estimate
            continue
        if key in playable:
            row[team] = costs[models[key]]
        if configured.get(key, 0) != row[slots]:
            raise ValueError(f"inconsistent grace limit for {key}")
        row[team], row[awake], row[slots] = proposed(key, models[key], stars[key], row[team], row[awake], row[slots])
        if row[slots] and key not in configured:
            caps.append([key, row[slots]])
