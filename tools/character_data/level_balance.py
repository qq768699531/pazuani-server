"""武将等级上限。只在导入时处理旧模板，保留独立配置和原始记录。"""

from collections import Counter, defaultdict
from statistics import median

from game.character_collection import is_artwork_only
from tools.character_data import character_reference as ref, stat_balance as stats


# FC2 和详情截图普通版的常见上限。低星样本集中于足轻、素浪人和初始武将。
COMMON = {1: 10, 2: 15, 3: 35, 4: 45, 5: 60, 6: 80, 7: 90}
# 同组神兽参照青龙的两阶记录，小猫参照银猫，其他强化猫参照对应金猫。
FORMS = {**ref.SAME_FORMS, **stats.VARIANTS,
         **{m: 1666 + m % 2 for m in (1665, 1668, 1669, 1670, 1671, 1673)},
         **{m: 426 for m in range(1381, 1385)},
         **{m: 425 for m in range(1385, 1390)},
         **{m: 424 for m in range(3091, 3095)}}


def reported():
    records = defaultdict(set)
    for kind, _, model, row, _ in ref.research_data.evidence():
        if (not row.get("maxLevel") or "maxLevel" in row.get("disputed", ())
                or any(row.get(k) for k in ("ambiguous", "conflict", "superseded", "statsFrom"))):
            continue
        if not model and kind == "FC2 图鉴":
            model = stats.FC2_FORMS.get(row["number"])
            if model and row["name"].strip() != ref.records()[model]["Japanese"].strip():
                raise ValueError(f"FC2 identity changed for {model}")
        if model:
            records[model].add(row["maxLevel"])
    return {k: next(iter(v)) for k, v in records.items() if len(v) == 1}


def complete(caps, routes):
    groups = stats.groups()
    pairs = ref.shiny_pairs()
    links = stats._links(routes, caps)
    facts = reported()
    result = {m: cap if cap != 100 else facts.get(m) for m, cap in caps.items()}
    families = defaultdict(Counter)
    for m, value in facts.items():
        if m in caps and m not in pairs and m not in stats.MATERIALS:
            star, _, series = groups[m]
            if series:
                families[star, series][value] += 1

    # 有记录的 254 对中 238 对相差五级，例外保留。缺资料的七星暂以已见最高 99 封顶。
    reverse = defaultdict(list)
    for shiny, (base, row) in pairs.items():
        if shiny in facts and not row.get("mirror"):
            reverse[base].append(facts[shiny] - 5)

    def estimate(m):
        star, _, series = groups[m]
        if reverse[m]:
            return round(median(reverse[m]))
        # 先取同系列众数，再用有记录的相邻进化形态约束范围。
        family = families[star, series]
        common = COMMON[star]
        if family:
            count = max(family.values())
            if count >= 3:
                common = min((v for v in family if family[v] == count), key=lambda v: (abs(v - common), v))
        bounds = [(groups[n][0], facts[n]) for n in links[m] if n in facts]
        lower = max((v for s, v in bounds if s < star), default=0)
        upper = min((v for s, v in bounds if s > star), default=100)
        if lower >= upper - 1:
            raise ValueError(f"inconsistent evolution levels for {m}")
        return min(upper - 1, max(lower + 1, common))

    for m in caps:
        if result[m] is None and m not in pairs:
            result[m] = estimate(m)
    for m, (base, _) in pairs.items():
        if m in caps and result[m] is None:
            result[m] = min(99, result[base] + 5)
    for m in caps:
        original = FORMS.get(m, ref.research_data.portrait_matches.get(str(m), {}).get("source"))
        if (caps[m] == 100 and m not in facts and original in caps
                and (m in FORMS or groups[m][:2] == groups[original][:2])):
            result[m] = result[original]
    return result


def initialize(data):
    models = {key: m for key, m, *_ in data["character_models"]["rows"]
              if not is_artwork_only(key, {"model_id": m})}
    table = data["character_parameters"]
    index = table["columns"].index("em_maxlv")
    rows = {models[r[0]]: r for r in table["rows"] if r[0] in models}
    caps = complete({m: r[index] for m, r in rows.items()}, data["evolution_routes"]["rows"])
    for m, value in caps.items():
        rows[m][index] = value
