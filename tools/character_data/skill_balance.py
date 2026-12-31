"""武将技能补录。只用于初始化和离线核对，不在玩家请求中推导。"""
from collections import Counter, defaultdict
from functools import cache

from game import puzzle_rules
from game.character_collection import is_artwork_only
from tools.character_data import character_reference as ref, stat_balance
from tools.character_data.character_sources import research_data

# 原资料明确无能力、未定立绘、素材卡不参与类推。
SKIP = stat_balance.MATERIALS | {4671, 10080, 5181, 10075, 100111, 100112}
ELEMENTS = "炎氷嵐聖魔"
BLADES = "火水風光闇"
# 只从有可执行参数的族推算，缺少战斗参数的特有技能不扩散到其他武将。
FAMILIES = ("の刀", "の召喚", "の円陣", "の休息", "戦術の達人", "斥候の達人", "戦略の達人")
SPECIALS = {x[1] for x in puzzle_rules.SPECIALS}


def _level(label):
    name, _, number = label.partition("LV")
    return name, int(number) if number.isdigit() else 1


def _family(label):
    name, _ = _level(label)
    return next((s for s in FAMILIES if name == s or name[1:] == s and name[0] in ELEMENTS + BLADES), None)


def _label(family, attr, level):
    prefix = (BLADES if family == "の刀" else ELEMENTS)[attr] if family.startswith("の") else ""
    return f"{prefix}{family}LV{min(3 if family == '斥候の達人' else 5, max(1, level))}"


@cache
def reports():
    """攻略号会漂移。没有模型匹配时，只接受唯一同名、同星、同属性的记录。"""
    groups = stat_balance.groups()
    identities = defaultdict(list)
    for m, row in ref.records().items():
        if m in groups and ref.reviewed(row):
            identities[row["Japanese"], *groups[m][:2]].append(m)
    values = defaultdict(lambda: defaultdict(set))
    for source, _, m, row, _ in research_data.evidence():
        if any(row.get(k) for k in ("ambiguous", "superseded", "provisional", "conflict", "inferred")):
            continue
        if source not in {"攻略表", "海报", "详情截图", "FC2 图鉴", "活动原图与截图", "报道编号", "报道未编号", "图鉴截图"}:
            continue
        attr = row.get("attribute")
        color = ELEMENTS.index(attr) if attr in tuple(ELEMENTS) else None
        if not m:
            candidates = identities[row.get("name"), row.get("stars"), color]
            if len(candidates) != 1:
                continue
            m, = candidates
        if m not in groups:
            continue
        star, a, _ = groups[m]
        if row.get("stars") not in (None, 0, star) or color not in (None, a):
            continue
        if m in ref.records() and row.get("name") != ref.records()[m]["Japanese"]:
            continue
        if row.get("special") in SPECIALS and "special" not in row.get("disputed", ()):
            values[m][0].add((row["special"], 0))
        if "skills" in row.get("disputed", ()):
            continue
        for i, text in enumerate(row.get("skills", [])[:4], 1):
            if not text:
                continue
            name, _, unlock = text.partition("[")
            name = name.strip().replace(" LV", "LV")
            values[m][i].add((name, int(unlock.rstrip("]")) if unlock else None))
    result = {}
    for m, slots in values.items():
        result[m] = {}
        for i, options in slots.items():
            names = {n for n, _ in options}
            limits = {v for _, v in options if v is not None}
            if len(names) == 1 and len(limits) <= 1:
                result[m][i] = (names.pop(), next(iter(limits), None))
    return result


def _nearest(samples, group, model):
    star, attr, series = group[model]
    for key in ((series, star, attr), (series, star, None), (None, star, attr), (None, star, None)):
        candidates = samples.get(key)
        if candidates:
            return min(candidates, key=lambda m: (abs(model - m), m))
    return None


def estimates(routes):
    group = stat_balance.groups()
    evidence = reports()
    samples = [defaultdict(list) for _ in range(3)]
    for m, slots in evidence.items():
        if m in SKIP:
            continue
        star, attr, series = group[m]
        for i in range(3):
            if i not in slots or i and not _family(slots[i][0]):
                continue
            for key in {(series, star, attr), (series, star, None), (None, star, attr), (None, star, None)}:
                samples[i][key].append(m)
    links = stat_balance._links(routes, group)
    pairs = ref.shiny_pairs()

    @cache
    def predict(m, i):
        star, attr, _ = group[m]
        if i in evidence.get(m, {}):
            return evidence[m][i][0]
        if m in ref.SAME_FORMS:
            return predict(ref.SAME_FORMS[m], i)
        if m in pairs:
            normal = predict(pairs[m][0], i)
            if not i or "LV" not in normal:
                return normal
            name, lv = _level(normal)
            return name + "LV" + str(max(lv, min(3 if name == "斥候の達人" else 5, lv + 1)))
        parent = next((n for n in sorted(links[m]) if group[n][0] < star and n not in SKIP), None)
        if parent is not None and parent not in pairs and parent not in ref.SAME_FORMS:
            label = predict(parent, i)
            if not i:
                return label
            if _family(label):
                return _label(_family(label), attr, _level(label)[1] + 1)
        other = _nearest(samples[i], group, m)
        if other is not None:
            label = evidence[other][i][0]
            if not i:
                return label
            return _label(_family(label), attr, _level(label)[1])
        if not i:
            return "一閃" if star == 1 else "兜割"
        return _label("の刀" if i == 1 else "の円陣", attr, star - 2)
    return predict


def _effect(label, types):
    # 与历史图鉴导入共用倍率编码，避免初始化时再次读取 seed_data。
    from tools import restore_characters, skill_presets

    name, lv = _level(label)
    skill = dict(name=name, level=lv)
    if name.endswith(("の刀", "の旗印", "の円陣")):
        targets = name.split("の")[0].replace("・", "")
        if targets in BLADES and len(targets) == 1:
            targets = ELEMENTS[BLADES.index(targets)]
        if not set(targets) <= set(ELEMENTS):
            return
        skill["rates"] = dict.fromkeys(targets, 1 + (-1 if name.endswith("の旗印") else 1) * .05 * lv)
    if name == "戦術の達人":
        skill["leaderBonus"] = 5 * (lv + 1)
    values = skill_presets.encode_generated_rates(restore_characters.skill_ratios(skill))
    if values["em_cnattypeid"]:
        return values
    kind = types.get(research_data.skill_types.get(name, {}).get("type"))
    if name in ("加護集めの達人", "金運上昇", "登用の達人"):
        kind = {"加護集めの達人": 101, "金運上昇": 43, "登用の達人": 8}[name]
        values["em_cnat_dropdaruma" if kind == 8 else "em_cnat_cf"] = 1 + .05 * lv
    elif "寄せ" in name or "除け" in name or "マタタビ粉" in name:
        kind = 41
    elif "磨き" in name or "塗り筆" in name:
        kind = 118
    elif name == "疾風の羽織":
        # 第71回 https://note.com/4ramak1/n/nafc99a29647f
        # 原包没有独立加骰枚举，借用大富翁活动类型，实际由 event_boards._cloak 按名结算。
        kind = 121
    elif name.startswith("周遊の縁"):
        kind = 121
    elif name == "反撃の名医":
        kind = 116
    elif kind not in (38, 41, 109, 110, 111, 112, 118, 121):
        from tools.character_data.skill_effect_fit import estimate
        if not kind or not estimate(kind, label, ""):
            return
    values["em_cnattypeid"] = kind
    return values


def _catalog(data):
    types = {name: value + 1 for enum, value, name in data["client_symbols"]["rows"]
             if enum == "PuzzleSkillType"}
    skills = data["skills"]["rows"]
    table = data["skill_effects"]
    effects = {r[0]: r[1:] for r in table["rows"]}
    labels = {r[0]: r[1] for r in skills}
    known = {}
    for key, label, _, effect in skills:
        kind, *params = effects[effect]
        if kind in range(1, 128) and (any(params) or kind in (38, 41, 110, 111, 112, 116, 118, 121)):
            known.setdefault(label.replace(" LV", "LV"), key)
    last = max(*effects, *labels)

    @cache
    def resolve(label):
        nonlocal last
        if label in known:
            return known[label]
        values = _effect(label, types)
        if not values:
            return None
        last += 1
        info = puzzle_rules.description(values["em_cnattypeid"] - 1)
        if label.startswith("疾風の羽織LV"):
            info = "すごろくで追加のサイコロが出ることがある。"
        skills.append([last, label, info + "（推定）", last])
        table["rows"].append([last] + [values[k] for k in table["columns"][1:]])
        labels[last] = label
        return last
    return labels, resolve


# 缺少同形态门槛时按攻略表常见组合拟定，不覆盖已有阶段。
STAGES = {3: (15,), 4: (20,), 5: (15,), 6: (10, 30, 99), 7: (10, 30, 99)}


def initialize(data):
    group = stat_balance.groups()
    evidence = reports()
    predict = estimates(data["evolution_routes"]["rows"])
    labels, resolve = _catalog(data)
    special = {row[0]: row[1] for row in data["specials"]["rows"]}
    by_name = {name: key for key, name in special.items()}
    overrides = {r[0] for r in data["character_special_overrides"]["rows"]}
    models = {r[0]: r[1] for r in data["character_models"]["rows"]}
    books = {r[0]: r[3] for r in data["characters"]["rows"]}
    rules = data["awakening_rules"]["rows"]
    reserved = {tuple(r[:3]): r for r in rules}
    counts = Counter()
    for row in data["character_skills"]["rows"]:
        key = row[0]
        m = models[key]
        if m in SKIP or is_artwork_only(key, {"model_id": m}):
            continue
        star, attr, _ = group[m]
        observed = evidence.get(m, {})
        if key not in overrides and special[row[1]] in ("", "なし"):
            row[1] = by_name[predict(m, 0)]
            counts["special", 0 in observed] += 1
        if m == 498:
            continue
        if labels[row[2]] in ("", "なし"):
            label = predict(m, 1)
            skill = resolve(label)
            if not skill:
                counts["unresolved", label] += 1
                skill = resolve(_label("の刀", attr, star - 2))
            row[2] = skill
            counts["base", labels[skill] == observed.get(1, (None,))[0]] += 1

        stages = {i: entry for i, entry in observed.items() if i >= 2}
        if not stages:
            if any(labels[k] not in ("", "なし") for k in row[3:]) or star < 3:
                continue
            label = predict(m, 2)
            family = _family(label) or "の円陣"
            if family == _family(labels[row[2]]):
                family = "の刀" if family == "の円陣" else "の円陣"
            start = min(_level(label)[1], 1 if family == "斥候の達人" else 3)
            stages = {i: (_label(family, attr, start + i - 2), limit)
                      for i, limit in enumerate(STAGES[star], 2)}
        for i, (label, limit) in stages.items():
            slot = i - 1
            if not limit or ("model", m, slot) in reserved:
                continue
            current = labels[row[i + 1]]
            book = reserved.get(("book", books[key], slot))
            if book:
                # 旧攻略号 6422 对应另一形态。仅替换未关联的旧模板，保留人工修改。
                stale = (m == 9171 and books[key] == 6422 and current in ("", "なし")
                         and book[3:] == [f"周遊の縁・たぬきLV{slot + 2}", limit])
                if not stale and book[3:] != [label, limit]:
                    continue
            if current in ("", "なし"):
                skill = resolve(label)
                if not skill:
                    counts["unresolved", label] += 1
                    continue
                row[i + 1] = skill
                current = labels[skill]
                counts["awake", i in observed] += 1
            if current.replace(" LV", "LV") == label:
                if book:
                    book[3] = current
                else:
                    rules.append(["model", m, slot, current, limit])
    return counts


def unmarked_description(text):
    return (text.removeprefix("【パラメータ推定】").removeprefix("（推定）")
            .removesuffix("（推定）"))


def mark_generated(data, previous):
    """按补录前的每个栏位判定来源，不能给同名的实证技能一起打标。"""
    groups = stat_balance.groups()
    books = {r[0]: r[3] for r in data["characters"]["rows"]}
    models = {r[0]: r[1] for r in data["character_models"]["rows"]}
    rules = {tuple(r[:3]): r for r in data["awakening_rules"]["rows"]}
    defs = {r[0]: r for k in ("specials", "skills") for r in data[k]["rows"]}
    effects = {r[0]: r for k in ("special_effects", "skill_effects") for r in data[k]["rows"]}
    next_id = max(*defs, *effects)
    tagged = {}
    generated = set()
    for row in data["character_skills"]["rows"]:
        key = row[0]
        m = models[key]
        for i, identifier in enumerate(row[1:]):
            if identifier == previous[key][i]:
                continue
            _, name, desc, _ = defs[identifier]
            if name.startswith("【生成】") or desc.startswith("【生成】"):
                continue
            if reports().get(m, {}).get(i, (None,))[0] == name.replace(" LV", "LV"):
                continue
            generated.add((key, i))
            effect = effects[identifier][1:]
            if i and effect[0] == 15:
                # 休息针对其他颜色，不能随立绘换色。缺依据时选本色召唤，已有召唤时选本色刀。
                other = row[3 if i == 1 else 2]
                family = "の刀" if effects[other][1] == 4 else "の召喚"
                attr = groups[m][1]
                lv = _level(name)[1]
                replacement = _label(family, attr, lv)
                if i > 1:
                    rule = rules.get(("book", books[key], i - 1)) or rules["model", m, i - 1]
                    if rule[3] != name:
                        raise ValueError(f"unmatched awakening rule: {m}/{i}")
                    rule[3] = replacement
                name = replacement
                effect = [1 if family == "の刀" else 4] + [0] * 16
                effect[4 + attr] = lv * 5 / 100
                desc = puzzle_rules.description(effect[0] - 1)
            marker = (i == 0, name, desc, tuple(effect))
            if marker not in tagged:
                next_id += 1
                tagged[marker] = next_id
                if i:
                    desc = "【生成】" + unmarked_description(desc)
                else:
                    name = "【生成】" + name
                definition = [next_id, name, desc, next_id]
                params = [next_id, *effect]
                data["skills" if i else "specials"]["rows"].append(definition)
                data["skill_effects" if i else "special_effects"]["rows"].append(params)
                defs[next_id], effects[next_id] = definition, params
            row[i + 1] = tagged[marker]
    return generated
