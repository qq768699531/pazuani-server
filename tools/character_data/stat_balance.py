"""武将三围导入。只填初始化模板中缺失的端点，运行时不读资料、不重算。"""

import csv
from collections import defaultdict
from functools import cache
from pathlib import Path
from statistics import median

from game.character_collection import is_artwork_only
from game.domain.training_cats import PROFILES
from tools.character_data import character_reference as ref


FIELDS = ("hp", "attack", "recovery", "maxHp", "maxAttack", "maxRecovery")
COLUMNS = tuple(f"em_{stat}{end}" for end in ("mini", "max") for stat in ("hp", "at", "re"))
ELEMENTS = "炎氷嵐聖魔"
# character_sources.json 的 FC2 旧号。跨版本推定只借三围，不绑定图鉴号。
FC2_FORMS = {1481: 1349, 1635: 1621, 1796: 2251, 1806: 2326, 1808: 1495}
# 纪念版同形态五属性女娲。以原图 No.2387 的 Lv1 三围为参照。
VARIANTS = {200015: 200019, 200016: 200019, 200017: 200019, 200018: 200019}
MATERIALS = set(PROFILES) | {788, 789, 790, 791, 1748, 1749, 1750, 8529, 8530, 8531}


@cache
def groups():
    """模型 -> 星级、属性、系列。stat_groups.csv 只保留缺资料和冲突项的现服分组。"""
    result = {m: (int(r["Rarity"]), int(r["Attribute"]) - 1, r["SeriesID"])
              for m, r in ref.records().items() if ref.reviewed(r)}
    for m, (_, star, attr) in ref.OTHER_BASES.items():
        result[m] = (star or 1, attr, None)
    for m, row in ref.extra_portraits().items():
        result[m] = (row["stars"], ELEMENTS.index(row["attribute"]), None)
    for key, row in ref.research_data.panels.items():
        if row.get("stars") and row.get("attribute") in tuple(ELEMENTS):
            result.setdefault(int(key), (row["stars"], ELEMENTS.index(row["attribute"]), None))
    for m, base in ref.SAME_FORMS.items():
        result[m] = result[base]
    for m, (base, _) in ref.shiny_pairs().items():
        result[m] = result[base]
    with Path(__file__).with_name("stat_groups.csv").open(encoding="utf8", newline="") as stream:
        for row in csv.DictReader(stream):
            result[int(row["model"])] = (int(row["stars"]), int(row["attribute"]), None)
    return result


@cache
def reported():
    """只用无冲突的端点作统计样本。保留实测 100，剔除中间等级和形态不明的记录。"""
    values = defaultdict(set)
    for kind, _, model, row, _ in ref.research_data.evidence():
        if (kind in ("立绘补录", "立绘暂称", "历史截图")
                or any(row.get(k) for k in ("ambiguous", "conflict", "superseded", "statsFrom"))):
            continue
        if not model and kind == "FC2 图鉴":
            model = FC2_FORMS.get(row["number"])
            if model and row["name"].strip() != ref.records()[model]["Japanese"].strip():
                raise ValueError(f"FC2 identity changed for {model}")
        if model not in groups():
            continue
        identity = ref.records().get(model)
        if identity and kind == "海报" and row["name"].strip() != identity["Japanese"].strip():
            continue
        star, attr, _ = groups()[model]
        if ((row.get("stars") and row["stars"] != star)
                or (row.get("attribute") and row["attribute"] != ELEMENTS[attr])):
            continue
        for j, field in enumerate(FIELDS):
            if type(row.get(field)) is int and field not in row.get("disputed", ()):
                values[model, j].add(row[field])
    return {key: next(iter(items)) for key, items in values.items() if len(items) == 1}


@cache
def samples():
    # 每个模型只计一次。成长倍率、闪光倍率都只取同形态成对资料。
    levels, premium, pools = (defaultdict(list) for _ in range(3))
    facts = reported()
    pairs = ref.shiny_pairs()
    for (m, j), value in facts.items():
        if m in MATERIALS or value <= 0:
            continue
        star, attr, series = groups()[m]
        if j < 3 and facts.get((m, j + 3), 0) > value:
            levels[star, j].append(facts[m, j + 3] / value)
        if m in pairs:
            base = pairs[m][0]
            if j < 3 and facts.get((base, j), 0) > 0:
                premium[star, j].append(value / facts[base, j])
            continue
        for group in {(series, attr), (series, None), (None, attr), (None, None)}:
            pools[star, j, group].append(value)
    return tuple({k: median(v) for k, v in table.items() if len(v) >= 3}
                 for table in (levels, premium, pools))


def _links(routes, models):
    adjacent = defaultdict(set)
    edges = {(a, b) for _, a, _, sa, _, b, _, sb in routes if a in models and b in models
             and (groups()[a][0], groups()[b][0]) == (sa, sb)}
    for key, row in ref.research_data.panels.items():
        parent = row.get("parent")
        if parent not in models or int(key) not in models:
            continue
        previous = ref.research_data.panels.get(str(parent))
        if previous and all(groups()[m][0] == panel["stars"] and
                            (m not in ref.records() or ref.records()[m]["Japanese"] == panel["name"])
                            for m, panel in ((parent, previous), (int(key), row))):
            edges.add((parent, int(key)))
    # 神兽图鉴 1418–1422 与 2793–2797 的同属性对应，仅用于估值。
    edges.update(((1664, 1665), (1666, 1667), (1668, 1669), (1670, 1671), (1672, 1673)))
    for a, b in edges:
        if a in models and b in models and groups()[b][0] == groups()[a][0] + 1:
            adjacent[a].add(b)
            adjacent[b].add(a)
    return adjacent


def complete(cards, routes):
    """输入为按模型索引的初始三围及满级三围。保留实值和独立人工配置。"""
    facts = reported()
    levels, premium, pools = samples()
    pairs = ref.shiny_pairs()
    adjacent = _links(routes, cards)
    result = {}
    for model, old in cards.items():
        result[model] = [facts.get((model, j)) if v == 100 else v for j, v in enumerate(old)]

    # 闪光版有原始端点而普通版全缺时，先反推普通版。同一模型的镜像不重复参与。
    reverse = defaultdict(list)
    for shiny, (base, row) in pairs.items():
        if shiny not in result or base not in result or row.get("mirror"):
            continue
        star = groups()[base][0]
        if groups()[shiny][0] != star:
            continue
        for j in range(3):
            anchor = facts.get((shiny, j))
            if anchor is None and (shiny, j + 3) in facts:
                anchor = facts[shiny, j + 3] / levels[star, j]
            if anchor:
                reverse[base, j].append(anchor / premium.get((star, j), premium[6, j]))

    def estimate(model, j):
        star, attr, series = groups()[model]
        # 无直接配对的七星闪光版暂用六星同字段倍率。
        if (model, j) in reverse:
            return median(reverse[model, j])
        original = VARIANTS.get(model, ref.SAME_FORMS.get(model))
        if original in result and result[original][j] is not None:
            return result[original][j]
        typical = pools[star, j, (None, None)]
        relatives = []
        for m in adjacent[model]:
            other = groups()[m][0]
            if (m, j) in facts:
                relative = facts[m, j] / pools[other, j, (None, None)]
            elif (m, j + 3) in facts:
                relative = facts[m, j + 3] / levels[other, j] / pools[other, j, (None, None)]
            else:
                continue
            relatives.append(typical * relative)
        if relatives:
            return median(relatives)
        if model in pairs:
            base = pairs[model][0]
            if base in result and groups()[base][0] == star:
                return result[base][j] * premium.get((star, j), premium[6, j])
        for group in ((series, attr), (series, None), (None, attr)):
            if (star, j, group) in pools:
                return pools[star, j, group]
        return typical

    # 先普通再闪光，避免导入顺序影响结果。单端缺值时按本卡另一端反推。
    for model in sorted(cards, key=lambda m: (m in pairs, m in ref.SAME_FORMS, m)):
        values = result[model]
        star = groups()[model][0]
        for j in range(3):
            low, high = values[j], values[j + 3]
            if low is not None and high is not None:
                continue
            factor = levels[star, j]
            if low is None:
                if high is not None:
                    value = high / factor
                elif model in PROFILES:
                    # 强化猫用同类金猫初值，小猫按星级中位数比例缩放。
                    source = 424 if star == 6 else 426
                    value = facts[source, j]
                    if star == 3:
                        value *= pools[3, j, (None, None)] / pools[5, j, (None, None)]
                else:
                    value = estimate(model, j)
                low = max(1, round(value))
            if high is None:
                # 同形态副本没有独立成长依据时沿用同卡上限，不把截图初值当成新的满级证据。
                original = VARIANTS.get(model, ref.SAME_FORMS.get(model))
                if original in result and result[original][j + 3] is not None:
                    high = max(low, result[original][j + 3])
                else:
                    high = max(low, round(low * factor))
            values[j], values[j + 3] = low, high
        if any(not 0 <= values[j] <= values[j + 3] for j in range(3)):
            raise ValueError(f"inconsistent endpoints for model {model}")
    return result


# 未能直接对应原图的旧模板，只处理核对过的初值。浅井三姊妹的星级缺失，
# 参照同名、同为 Lv60 且初值接近的 1222 分组，不修改实际星级。
FLAT_TEMPLATES = {
    387: (889, 824, 542), 664: (896, 816, 240), 1294: (1083, 1053, 168),
    1949: (872, 624, 213), 2331: (1011, 1358, 125),
    8529: (500, 20, 150), 8530: (800, 30, 200), 8531: (1000, 40, 250),
}


def growth_caps(cards, routes):
    """仅为两端重复的模板补满级值。配对样本只取原始记录，估值不向下传播。"""
    facts = reported()
    levels = samples()[0]
    pairs = ref.shiny_pairs()
    adjacent = _links(routes, cards)
    ratios = {}
    pools = defaultdict(list)
    for (m, j), low in facts.items():
        high = facts.get((m, j + 3))
        if m in MATERIALS or j >= 3 or not low or not high or high <= low:
            continue
        star, _, series = groups()[m]
        ratios[m, j] = high / low
        if series:
            pools[star, series, j].append((high / low, high - low))

    def factor(m, j, value):
        star, _, series = groups()[1222 if m == 1294 else m]
        base = pairs[m][0] if m in pairs else m
        if (base, j) in ratios and groups()[base][0] == star:
            # 闪光初值可能偏科，以普通版增量和同星倍率约束单项极端放大。
            gain = facts[base, j + 3] - facts[base, j]
            return median((ratios[base, j], 1 + gain / value, levels[star, j]))
        family = pools[star, series, j]
        typical = levels[star, j]
        if len(family) >= 3:
            factors, gains = zip(*family)
            typical = median((typical, median(factors), 1 + median(gains) / value))
        # 进化前后用相对各自星级的成长偏差，避免直接套用低星倍率。
        related = [levels[star, j] * ratios[n, j] / levels[groups()[n][0], j]
                   for n in adjacent[m] | adjacent[base] if (n, j) in ratios]
        return (typical + median(related)) / 2 if related else typical

    bonuses = defaultdict(list)
    for shiny, (base, _) in pairs.items():
        if all((k, j) in facts for k in (base, shiny) for j in range(3, 6)):
            total = sum(facts[base, j] for j in range(3, 6))
            bonuses[groups()[base][0]].append(sum(facts[shiny, j] for j in range(3, 6)) / total)

    result = {}
    for m, values in cards.items():
        if values[:3] != values[3:]:
            continue
        source = VARIANTS.get(m, ref.research_data.portrait_matches.get(str(m), {}).get("source", m))
        low = tuple(values[:3])
        if low != FLAT_TEMPLATES.get(source, tuple(facts.get((source, j)) for j in range(3))):
            continue
        # FC2 No.153 的恢复及 No.814 的三围均有相同的初值和满级记录。
        result[m] = []
        for j, v in enumerate(low):
            cap = facts.get((m, j + 3), facts.get((source, j + 3)))
            if cap is None:
                cap = max(v + 1, round(v * factor(source, j, v)))
                # 二星素浪人只有初值，避免低星样本把生命推到下一阶初值的两倍。
                if source in (61, 65, 69):
                    cap = min(cap, facts[source + 1, j])
            result[m].append(cap)

    # 普通版与闪光版的强项可能不同。总和倒挂时仅缩放缺失的增量，保留各自初值。
    for shiny, (base, _) in pairs.items():
        if not (base in result or shiny in result) or base not in cards or shiny not in cards:
            continue
        star = groups()[base][0]
        if len(bonuses[star]) < 3 or groups()[shiny][0] != star:
            continue
        normal = sum(result.get(base, cards[base][3:]))
        special = sum(result.get(shiny, cards[shiny][3:]))
        if special >= normal:
            continue
        m = shiny if shiny in result else base
        if any((m, j) in facts for j in range(3, 6)):
            continue
        bonus = median(bonuses[star])
        target = normal * bonus if m == shiny else special / bonus
        low = cards[m][:3]
        gain = sum(result[m]) - sum(low)
        if gain > 0 and target > sum(low):
            scale = (target - sum(low)) / gain
            result[m] = [a + max(1, round((b - a) * scale)) for a, b in zip(low, result[m])]
    return result


def initialize(data):
    models = {key: m for key, m, *_ in data["character_models"]["rows"]
              if not is_artwork_only(key, {"model_id": m})}
    table = data["character_parameters"]
    cols = [table["columns"].index(k) for k in COLUMNS]
    hp = table["columns"].index("em_hpnow")
    rows = {models[r[0]]: r for r in table["rows"] if r[0] in models}
    if len(rows) != len(models):
        raise ValueError("missing or duplicate stat model")
    cards = {m: [r[i] for i in cols] for m, r in rows.items()}
    routes = data["evolution_routes"]["rows"]
    cards = complete(cards, routes)
    rates = [table["columns"].index(f"em_{stat}rate") for stat in ("hp", "at", "re")]
    level = table["columns"].index("em_maxlv")
    for m, high in growth_caps(cards, routes).items():
        row = rows[m]
        if row[level] <= 1 or any(row[i] != 1.0 for i in rates):
            continue
        cards[m][3:] = high
        if cards[m][:3] == high:
            # player_rates 对三项都固定的卡保留原始倍率，模板 1 会导致每级多加一点。
            for i in rates:
                row[i] = 0.0
    for m, values in cards.items():
        row = rows[m]
        if row[hp] == row[cols[0]]:
            row[hp] = values[0]
        for i, v in zip(cols, values):
            row[i] = v
