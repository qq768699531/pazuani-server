"""Generate an isolated test catalog. No original server tuning or assignments are implied."""

import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile

import character_definitions
from database import definitions
import puzzle_rules


# Each entry describes a simulated activation window, in PuzzleSkillType order.
# The game client still evaluates its own actual board and attack conditions.
TRIGGERS = (
    "対象属性の攻撃時", "対象属性から被弾時", "攻撃命中時", "ブロック補充時",
    "総大将の攻撃時", "総大将の被弾時", "助っ人の攻撃時", "だるま抽選時",
    "アイテム抽選時", "合戦報酬の受取時",  # 0–9
    "回復ブロック消去時", "敵の登場時", "演習ボス撃破時", "被弾時に確率で",
    "ブロック補充時", "味方の攻撃時", "味方の被弾時", "被弾時に確率で",
    "被弾時", "指定種族への攻撃時",  # 10–19
    "経験値獲得時", "チケット抽選時", "体力半分以下", "致命傷を受けた時",
    "攻撃時", "操作開始時", "攻撃命中時", "通常攻撃時", "通常攻撃時に確率で",
    "敵カウントが1の時",  # 20–29
    "編成時", "連鎖時", "複数属性消去時", "必殺技発動時", "控えの必殺形完成時",
    "カウント追加時", "全消し時", "被弾後", "弱点攻撃時", "指定種族からの被弾時",
    "遭遇抽選時", "ブロック消去時", "合戦報酬の受取時", "体力半分以下で被弾時",
    "追撃時", "体力半分以上で致命傷を受けた時", "体力半分以下で被弾時",
    "体力半分以下で攻撃時", "未攻撃のターン", "連鎖後の被弾時",
    "残り体力に応じて", "体力半分以下", "残り体力に応じて", "被弾時の体力に応じて",
    "カウント追加を受けた時", "ブロック増加を受けた時", "ブロック減少を受けた時",
    "必殺攻撃を受けた時", "異なる属性を消した時", "通常攻撃時",
    "味方が3人以下", "消去後の被弾時", "総大将または助っ人の攻撃時",
    "規定手数内に消去時", "味方の属性が一致した時", "規定手数内の消去後",
    "属性相性の判定時", "規定手数内に消去時", "敵の登場時に確率で", "控えの必殺形完成時",
    "敵のカウントが最小の時", "規定手数内に消去時", "カウント追加時", "連鎖数に応じて",
    "連鎖した属性数に応じて", "編成時", "編成時", "攻撃ブロック消去時",
    "指定条件を満たした時", "連鎖攻撃時",
    "あに玉抽選時", "あに玉獲得時", "同時消去時", "分割消去時", "回避成功後",
    "敵カウントに応じて", "必殺形の判定時", "あに玉獲得時", "必殺技使用時", "未攻撃の次ターン",
    "必殺技判定時", "敵の行動前", "敵の能力発動時", "敵の攻撃時", "回復時",
    "連続攻撃時", "指定色を消さなかった時", "戦闘開始時", "会心ブロック消去時",
    "被弾時または弱点攻撃時",
    "加護抽選時", "強敵への攻撃時", "総大将に設定時", "指定必殺形の消去時",
    "ブロック消去時", "連鎖時", "回復ブロック消去時", "自分と助っ人のレベルに応じて",
    "探索の歩数補充時", "探索の移動判定時",
    "毒床を踏んだ時", "溶岩床を踏んだ時", "探索の遭遇判定時", "探索移動後",
    "探索ボスへの攻撃時", "反撃時", "探索アイテム獲得時", "武将ドロップ時",
    "探索の扉に到達時", "総大将に設定時",
    "すごろくエリア選択時", "通常攻撃時", "すごろくの出目判定時", "強敵メダル獲得時",
    "規定手数内に消去時", "部隊の属性判定時", "属性攻撃時と操作開始時",
)


def simulate(index, stage):
    """Test compatibility values for base and three awakening grades."""
    if type(stage) is not int or stage not in range(4):
        raise ValueError("invalid awakening stage")
    param = puzzle_rules.skill_preset(index)
    rate = (1.1, 1.15, 1.2, 1.3)[stage]
    reduction = (0.9, 0.85, 0.8, 0.7)[stage]
    chance = (10, 15, 20, 30)[stage]
    count = (1, 1, 2, 3)[stage]
    for field, value in param.items():
        if value == 1.1:
            param[field] = rate
        elif value == 0.9:
            param[field] = reduction
        elif value == 0.1:
            param[field] = chance / 100
    if index in (11, 26, 68, 91):
        param["em_cnat_countup"] = count
    if index in (13, 17, 23, 28, 46, 68, 98):
        param.update(em_cnat_ci=chance, em_cnat_cf=chance / 100)
    elif index in (22, 43, 45, 47, 51, 52, 53):
        param.update(em_cnat_ci=50, em_cnat_cf=reduction if index in (43, 53) else rate)
    elif index in (39, 48, 49, 61, 65, 122):
        param.update(em_cnat_ci=1, em_cnat_cf=reduction)
    elif index in (59, 104, 105, 121):
        param.update(em_cnat_ci=count + 1, em_cnat_cf=rate)
    elif index in (25, 87, 108, 116, 126):
        param.update(em_cnat_ci=count, em_cnat_cf=rate)
    elif index in (40, 112, 113):
        param.update(em_cnat_ci=chance, em_cnat_cf=chance / 100)
    elif index in (73, 74, 106, 107):
        param["em_cnat_bossget"] = (1.5, 1.6, 1.7, 1.8)[stage]
    elif index in (19, 31, 41, 60, 63, 67, 71, 79, 82, 83, 85, 124):
        param.update(em_cnat_ci=1 if index == 19 else 3, em_cnat_countup=5,
                     em_cnat_cf=rate, em_cnat_bossget=1.5)
    elif index not in (24, 27, 34, 36, 44, 54, 55, 56, 57, 69, 92, 102, 109, 110, 111, 118):
        param["em_cnat_cf"] = rate
    return param


def generate(destination):
    """Publish only a complete validated copy. Never overwrite an existing database."""
    destination = Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    if len(TRIGGERS) != len(puzzle_rules.SKILL_NAMES):
        raise ValueError("missing simulated trigger")
    with tempfile.TemporaryDirectory(dir=destination.parent) as folder:
        path = Path(folder) / "definitions.sqlite"
        definitions.initialize(path)
        with closing(sqlite3.connect(path)) as db, db:
            records, indexes = definitions.read_connection(db)
            size = len(TRIGGERS)
            first = 1 + max(row["id"] for rows in records[2:4] for row in rows)
            for stage in range(4):
                for index, trigger in enumerate(TRIGGERS):
                    identifier = first + stage * size + index
                    name = puzzle_rules.SKILL_NAMES[index]
                    skill = dict(id=identifier, effect_id=identifier, name=f"{name} {stage + 1}",
                                 description=f"テスト用・{trigger}、{name}。")
                    definitions.insert_skill_with_effect(db, skill, dict(
                        id=identifier, param=simulate(index, stage)))
            for position, row in enumerate(sorted(records[1], key=lambda entry: entry["id"])):
                base = first + position % size
                other = first + (position + 37) % size
                db.execute("""UPDATE character_parameters SET skill_1=?, skill_2=?, skill_3=?, skill_4=?,
                           awake_skill_1=1, awake_skill_2=5, awake_skill_3=10 WHERE id=?""",
                           (base, other + size, other + 2 * size, other + 3 * size, row["id"]))
            updated, indexes = definitions.read_connection(db)
            catalog = character_definitions.parse(*updated, indexes=indexes)
        os.link(path, destination)
        return len(catalog)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    print("Simulated characters:", generate(parser.parse_args().destination))
