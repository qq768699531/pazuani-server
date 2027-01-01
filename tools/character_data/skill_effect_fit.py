"""原包 v63000 ARM64 读取的技能字段。仅离线补录全空效果，强度无记录时按等级拟定。"""
from collections import Counter
import re

from tools.character_data import skill_balance


COLORS = dict(zip("炎氷嵐聖魔", ("red", "blue", "green", "yellow", "purple")))
ALIASES = str.maketrans("火水風光闇", "炎氷嵐聖魔")
RACES = {"梨族": 20, "黒猫族": 21, "羅刹": 2, "巨人": 3, "幻獣": 4, "神": 5, "竜": 6, "妖": 7}
# 同族技能和 PuzzleSkillType 对照，未命中的类型不启用。
KINDS = {
    "闘気攻化": 76, "武闘気血気": 76, "士気鼓舞": 36, "連激の名手": 74,
    "虚勢の刃": 53, "剛毅の心": 24, "消しの名刀": 68, "連激の達人": 32,
    "多色攻撃": 59, "周遊の縁": 121, "磨き": 118, "寄せ": 41, "除け": 41,
}


def _colors(name, text):
    # 「疾風」「逆風」等固有名不决定属性。先取明确属性串或能力说明中的目标。
    target = re.search(r"(?:^|・)([炎氷嵐聖魔火水風光闇命]+)(?:$|の|消し|連激|・)", name)
    if target:
        return target[1].translate(ALIASES).replace("命", "")
    match = re.search(r"([炎氷嵐聖魔][炎氷嵐聖魔・と]*)(?:属性|の|ブロック|を)", text)
    return match[1] if match else ""


def _number(text, suffix, default):
    match = re.search(r"(\d+)" + suffix, text)
    return int(match[1]) if match else default


def estimate(kind, label, text):
    name, lv = skill_balance._level(label.replace(" LV", "LV"))
    lv = max(1, min(10, lv))
    delta = lv * 5 / 100
    full = 1 + delta
    chance = min(.8, (lv + 1) / 10)
    targets = _colors(name, text)
    colors = {field: full for color, field in COLORS.items() if color in targets}
    all_colors = dict.fromkeys(COLORS.values(), full)
    values = {}
    if kind in (1, 2, 3, 4, 15, 31):
        # docs/CHARACTER_RESEARCH.md：攻防及召唤是增量，休息与圆阵是完整系数。
        pink_target = "命" in name or "回復ブロック" in text
        if not colors and not pink_target and "～" not in name:
            colors = all_colors
        if kind in (15, 31):
            values = dict.fromkeys(COLORS.values(), 1.)
        values.update(dict.fromkeys(colors, {15: 1 - delta, 31: full}.get(kind, delta)))
        if kind in (4, 15):
            pink = lv * 5 if pink_target else 0
            values["pink"] = pink if kind == 4 else 100 - pink
    elif kind in (5, 6, 7, 8, 9, 10, 12, 13, 21, 43, 101):
        field = {5: "leaderat", 6: "leaderdf", 7: "friendat", 8: "dropdaruma", 9: "dropitem",
                 10: "dropbox", 12: "countup", 13: "bossget"}.get(kind, "cf")
        # FC2 能力一覧：戦術・交渉・斥候。奖励倍率由 puzzle_rules.reward_rates 读取。
        values[field] = {5: delta + .05, 6: delta, 7: 2 * delta, 12: min(lv, 3)}.get(kind, full)
    elif kind == 109 and name == "ウォークプラス":
        # event_cards.csv 的 LV1 确认加步，步数按既有 LV4 加四步推算。
        values["ci"] = lv
    elif kind == 11:
        values["pink"] = 100 * lv  # 0x79B284，加算量
    elif kind == 14:
        values["leaderdf"] = delta  # 0x799964，乘 1000 后与随机数比较
    elif kind in (16, 17, 49):
        values["red"] = delta
    elif kind in (20, 40):
        race = next((v for k, v in RACES.items() if k in name or k in text), None)
        if "妖魔" in name + text:
            race = 0  # 0x79C050 排除 ETC
        if race is not None:
            values.update(ci=race, cf=full if kind == 20 else delta)
    elif kind in (23, 24, 52):
        # 0x79B8F0、0x799C80：ci 是剩余 HP 百分比。背水的 cf 是最大增量。
        values.update(ci=_number(text, "%", 50), cf=chance if kind == 24 else 2 * delta)
        if kind == 52:
            values["red"] = .1
    elif kind in (25, 28):
        values["cf"] = 1. if "2回行う。" in text else chance
    elif kind == 26:
        values["cf"] = .25 * lv  # 0x51DD24
    elif kind in (27, 60):
        # 0x7A0164、0x79FA60：起始概率、每次衰减、下限；0x7A0CB0 读取延迟回合。
        values.update(dropdaruma=chance, dropitem=.1, dropbox=0.)
        if kind == 27:
            values["ci"] = 1
    elif kind == 29:
        values = dict.fromkeys(colors or all_colors, lv / 100)
    elif kind in (30, 34, 102, 115):
        values["cf"] = full
    elif kind == 32:
        # 0x79C8E8：连击 >= ci 才乘 cf。
        limit = {"六": 6, "八": 8, "十二": 12, "十六": 16, "八周年": 8}.get(name.split("・")[-1], 8)
        values.update(ci=_number(text, "連", limit), cf=1 + 2 * delta)
    elif kind == 33:
        values.update(ci=_number(text, "(?:種類|色)", 5), cf=1 + 2 * delta)
    elif kind == 36:
        values.update(ci=2, cf=lv / 100)  # 0x79C7DC，每回合增量
    elif kind in (38, 116):
        # 0x5233C0、0x52345C：随机整数 [0,100) < ci 后读取 cf。
        # 第71回玩家记录及 docs/VIDEO_923.md 仅支持名人高频，概率与倍率拟定。
        expert = "名人" in name or "高確率" in text
        values.update(ci=min(95, (35 if expert else 10) + lv * 8), cf=full)
        if kind == 116:
            values["bossget"] = delta
    elif kind in (39, 59):
        values = dict.fromkeys(colors or all_colors, {2: 1.5, 3: 1.75, 4: 2.}.get(lv, full)
                               if kind == 39 else 1.)
    elif kind in (42, 64, 68, 72, 125):
        values = colors or all_colors
        values.update(ci=_number(text, "個", {72: 30, 125: 10}.get(kind, 6)))
    elif kind == 44:
        values.update(ci=1, cf=_number(text, "%", 50) / 100, red=delta)
    elif kind == 45:
        values["cf"] = delta
    elif kind in (46, 47):
        values.update(ci=1, dropdaruma=.25, dropitem=.75, dropbox=chance)
    elif kind in (50, 62):
        values = dict.fromkeys(colors or all_colors, delta)
        values["ci"] = _number(text, "(?:個|連)", 6)
    elif kind == 51:
        values = colors or all_colors
        values.update(ci=20, cf=delta / 20, bossget=1 + delta * 2)
    elif kind in (53, 54):
        values.update(ci=2 if "背水" in name else 1, dropitem=delta, dropbox=0.)
    elif kind == 63:
        values.update(leaderat=delta, friendat=delta)
    elif kind == 65:
        values = dict.fromkeys(colors or all_colors, delta)
        values.update(countup=1, ci=2, cf=lv / 100)  # 0x79D6C8，至少两人
    elif kind in (71, 86):
        values.update(ci=6 if kind == 71 else 1, leaderat=1 if kind == 71 else 6,
                      cf=full, bossget=1 + 2 * delta, countup=2 if "味方全体" in text else 0)
    elif kind == 69:
        values.update(ci=1, cf=chance)
    elif kind == 73:
        values = dict.fromkeys(colors or all_colors, 1.)
        values.update(ci=2, cf=lv / 100)
    elif kind in (74, 75):
        # GetRate_COMBO_DAMAGE_UP_S / ATTRIBUTE_DAMAGE_UP_S，两个端点不得重合。
        lo, hi = (3, 6) if kind == 75 else (4, 12)
        start = _number(text, "(?:連激|色)から", lo)
        end = _number(text, "(?:連激|色)で最大", hi)
        values.update(ci=start, countup=max(start + 1, end), cf=full, bossget=1 + 3 * delta)
    elif kind == 120:
        # 0x78A608、0x78AAF0：解除总大将限制，沿用属性开关和攻击倍率。
        values = dict.fromkeys(colors, 1.)
        values["leaderat"] = full
    elif kind == 124:
        # 0x79BB54、0x7A1EF4：countup=0 只增强自身。幻玉增幅按同级强敌增伤推算。
        values.update(countup=0, cf=full, bossget=full)
    elif kind == 126:
        # 0x78BD14 的跳表按部队属性种数选一个倍率，分别与 HP、攻击、回复系数相乘。
        # 五色取同级神气上限，中间各档线性估计。回天不改攻击。
        fields = ("leaderdf", "dropdaruma", "dropitem", "dropbox", "bossget")
        values = {field: 1 + lv * count / 100 for count, field in enumerate(fields, 1)}
        values.update(cf=1., friendat=1., leaderat=1. if name == "神彩全照" else 0.)
    elif kind == 76:
        # SetGameBattleDataSkillUsed 0x78AAE4：ci=1 允许队员，颜色为开关。
        values = dict.fromkeys(colors or all_colors, 1.)
        values["ci"] = int("総大将" not in text)
        if "HP" in text or not text:
            values["cf"] = full
        if "攻撃" in text or not text:
            values["leaderat"] = full
        if "回復" in text or "血気" in name:
            values["friendat"] = full
    elif kind == 98:
        # 0x78A90C 起，三个开关分别控制 HP、攻击、恢复。
        values = dict.fromkeys(colors or all_colors, 1.)
        values.update(dropitem=1., bossget=full)
        if "HP" in text:
            values.update(dropdaruma=1., cf=.9)
        else:
            values.update(dropbox=1., leaderat=.9)
    elif kind == 77:
        values.update(ci=2, cf=delta)
    elif kind == 78:
        values = dict.fromkeys(colors or all_colors, 1.)
        values.update(ci=_number(text, "の倍数", 2), leaderat=full, friendat=.9)
    elif kind == 79:
        values.update(ci=10 + lv * 5, cf=1.5)
    elif kind in (80, 83, 85):
        values = dict.fromkeys(colors or all_colors, 1.)
        values.update(ci=2, leaderat=6, cf=full, bossget=1 + 2 * delta)
    return values


def _stages(data, names):
    rules = data["awakening_rules"]["rows"]
    reserved = {tuple(row[:3]): row for row in rules}
    books = {k: book for k, _, _, book in data["characters"]["rows"]}
    models = {row[0]: row[1] for row in data["character_models"]["rows"]}
    groups = skill_balance.stat_balance.groups()
    evidence = skill_balance.reports()
    for key, _, _, *awake in data["character_skills"]["rows"]:
        model = models[key]
        if model in skill_balance.SKIP or model not in groups:
            continue
        slots = {i: names[n] for i, n in enumerate(awake, 1) if names[n] not in ("", "なし")}
        if not slots:
            continue
        limits = {}
        for i, label in slots.items():
            entry = reserved.get(("book", books[key], i), reserved.get(("model", model, i)))
            if entry:
                # 旧图鉴号漂移，仅纠正仍是原模板且已绑定另一能力的四种形态。
                old = {
                    (1549, 1378): ("赤と緑のマタタビ団子LV2", 8),
                    (2338, 1811): (f"新年最初の運試しLV{i}", (10, 30, 99)[i - 1]),
                    (5258, 4255): ("ちびねこ除け瓶LV2", 10),
                    (8865, 6132): ("赤ねこ銀塗り筆LV3", 10),
                }.get((model, books[key]))
                if entry[0] == "book" and old == tuple(entry[3:]):
                    entry[3] = label
                limits[i] = entry[4] if entry[3] == label else 0
        star = groups[model][0]
        usual = skill_balance.STAGES.get(star, (15,))[0]
        defaults = (usual, 50, 99) if star < 6 else (10, 30, 99)
        for i, label in slots.items():
            if i in limits:
                continue
            observed, limit = evidence.get(model, {}).get(i + 1, (None, None))
            if observed != label.replace(" LV", "LV") or limit is None:
                lower = max([v for j, v in limits.items() if j < i] + [0])
                upper = min([v for j, v in limits.items() if j > i and v] + [100])
                limit = min(upper - 1, max(lower + 1, defaults[i - 1]))
                if limit <= lower:
                    continue
            rules.append(["model", model, i, label, limit])
            limits[i] = limit


def initialize(data):
    names = {r[0]: r[1] for r in data["skills"]["rows"]}
    used = {n for row in data["character_skills"]["rows"] for n in row[2:]}
    table = data["skill_effects"]
    effects = {row[0]: row for row in table["rows"]}
    columns = {name.removeprefix("em_cnat_"): i for i, name in enumerate(table["columns"])}
    changed = Counter()
    for definition in data["skills"]["rows"]:
        key, label, text, effect = definition
        row = effects[effect]
        if key not in used or label in ("", "なし") or any(row[2:]):
            continue
        kind = row[1] or next((k for part, k in KINDS.items() if part in label), 0)
        values = estimate(kind, label, text)
        if not values and (row[1] or kind not in (41, 118, 121)):
            continue
        row[1] = kind
        for field, value in values.items():
            row[columns[field]] = value
        if values:
            from game import puzzle_rules
            detail = skill_balance.unmarked_description(text) or puzzle_rules.description(kind - 1)
            definition[2] = "【パラメータ推定】" + detail
        changed[kind] += 1
    _stages(data, names)
    return changed
