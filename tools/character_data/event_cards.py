"""同形态的活动面板。原图链接见 event_cards.csv，只用于初始化。"""
import csv
from pathlib import Path

from game import puzzle_rules
from tools.character_data import skill_effect_fit


def _effect(label):
    name = label.split("LV")[0]
    # 保留原图给出的条件。倍率沿用已采用的同类技能推算。
    for prefix, detail in (
        ("神気攻化", "HP・攻撃力"), ("神気血気", "攻撃力・回復力"),
        ("神気全照", "HP・攻撃力・回復力"), ("刃気刀化", "攻撃力"),
        ("武神慈善", "総大将の時、HP・攻撃力・回復力"), ("武闘気血気", "総大将の時、攻撃力・回復力"),
    ):
        if name.startswith(prefix + "・"):
            return 76, detail + "が上昇する。"
    if name.endswith("の休息"):
        return 15, puzzle_rules.description(14)
    if name.endswith("消しの名刀"):
        return 125, "1ターンで対象色を合計10個以上消すと攻撃力が上がる。"
    if name.startswith("無色の名刀"):
        count = 20 if "二零四零式" in name else 30
        return 72, f"1ターンでブロックを{count}個以上消すと攻撃力が上がる。"
    if name == "疾風の法被":
        return 121, "すごろく専用。1～3の目のサイコロが追加で出る。"
    if name == "紫ねこ金塗り筆":
        return 118, "合戦で落ちた紫ねこが金たぬきに変わることがある。"
    if name == "金星たぬき寄せ大鐘":
        return 41, "金星たぬきに出会いやすくなる。"
    if name == "四二式・連激":
        return 74, "4連激から最大12連激まで攻撃力が上昇する。"
    if name == "八二式・炎連激の猛者":
        return 80, "8連激から最大12連激まで炎属性の攻撃力増大"
    if name == "二五式・炎連激の達人":
        return 80, "炎の2連激から最大5連激まで炎属性の攻撃力増加"
    if name.startswith("大将の刃気"):
        return 120, "「総大将の時」の条件無効かつ対象属性の攻撃力増大"
    if name == "神彩回天":
        return 126, "部隊の属性種が多いほど全体のHP・回復が上昇"
    if name == "強敵殺し・宝刀":
        return 124, "全強敵への自分の攻撃力が増し、かつ幻玉の獲得量増加"
    if name == "神彩全照":
        return 126, "部隊の属性種が多いほど全体のHP・攻撃・回復が上昇"
    kinds = {"聖の召喚": 4, "指南の仙人": 5, "商売の達人": 10, "必殺技の達人": 34,
             "畏怖の眼光": 69, "総大将の軍略": 70, "強敵殺し": 102}
    kind = kinds[name]
    return kind, puzzle_rules.description(kind - 1)


def _skills(data, labels):
    skills = data["skills"]["rows"]
    table = data["skill_effects"]
    columns = [c.removeprefix("em_cnat_") for c in table["columns"][2:]]
    ids = {name: k for k, name, text, _ in skills if not text.startswith("【生成】")}
    key = max(r[0] for t in ("skills", "specials", "skill_effects", "special_effects") for r in data[t]["rows"])
    for label in sorted(labels - ids.keys()):
        key += 1
        kind, detail = _effect(label)
        values = skill_effect_fit.estimate(kind, label, detail)
        if kind == 80:
            start, end = (8, 12) if label.startswith("八二式") else (2, 5)
            values.update(ci=start, leaderat=end)
        prefix = "【パラメータ推定】" if values else ""
        skills.append([key, label, prefix + detail, key])
        table["rows"].append([key, kind, *(values.get(c, 0) for c in columns)])
        ids[label] = key
    return ids


def initialize(data):
    with Path(__file__).with_suffix(".csv").open(encoding="utf8", newline="") as stream:
        cards = list(csv.DictReader(stream))
    models = {int(r["model"]) for r in cards}
    matched = [(m, k) for k, m, *_ in data["character_models"]["rows"] if m in models]
    keys = dict(matched)
    if len(keys) != len(cards) or len(matched) != len(cards):
        raise ValueError("ambiguous event card model")
    ids = _skills(data, {r[field] for r in cards for field in ("normal", "awake")})
    params = data["character_parameters"]
    fields = {field: params["columns"].index(column) for field, column in
              (("cost", "cost"), ("hp", "em_hpmax"), ("attack", "em_atmax"), ("recovery", "em_remax"))}
    specials = {geo: k for k, geo, *_ in data["special_effects"]["rows"] if k == 2000 + geo}
    stats = {r[0]: r for r in params["rows"]}
    links = {r[0]: r for r in data["character_skills"]["rows"]}
    rules = data["awakening_rules"]["rows"]
    replaced = {(model, 1) for model in models}
    stages = []
    generated = {k for k, _, text, _ in data["skills"]["rows"] if text.startswith("【生成】")}
    for card in cards:
        model = int(card["model"])
        key = keys[model]
        for field, column in fields.items():
            stats[key][column] = int(card[field])
        link = links[key]
        link[1:4] = [specials[int(card["geo"])], ids[card["normal"]], ids[card["awake"]]]
        # 同形态 9013 的攻略记录为 +0/+15/+40。未标注的六星探索卡按同系列 7908 推算。
        level = {"10": 10, "最初から": 0, "": 10}[card["unlock"]]
        stages.append(["model", model, 1, card["awake"], level])
        for slot in (2, 3):
            if link[slot + 2] in generated:
                link[slot + 2] = ids["なし"]
            if link[slot + 2] == ids["なし"]:
                replaced.add((model, slot))
                # 0x66B350 从第三槽倒查，空槽不能用 0 遮蔽已配置的第一槽。
                stages.append(["model", model, slot, "なし", puzzle_rules.NO_AWAKENING])
    rules[:] = [r for r in rules if r[0] != "model" or (r[1], r[2]) not in replaced]
    rules.extend(stages)
