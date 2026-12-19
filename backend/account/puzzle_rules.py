"""Pazuani client types. Japanese labels and ordinary parameter presets are test compatibility data."""

import copy

from database import definition_fields


# GamePuzzle.CheckSpecialType (base shapes), GameDamageData._specialAttackDamageRate.
# Each slash starts a new row. Ratings exclude awakening and other battle modifiers.
# Japanese names 1–15: https://app.famitsu.com/20130214_128894/
# 16–20 use provisional katakana readings for test compatibility.
SPECIALS = (
    ("ISSEN", "一閃", "####", 1),
    ("KABUTOWARI", "兜割", "#/#/#/#", 1),
    ("OUKA", "桜華", "#./##/#.", 1.5),
    ("URAOUKA", "裏桜華", ".#/##/.#", 1.5),
    ("SEITOTU", "星突", "##/##", 1.5),
    ("ZYUUMONZI", "十文字", ".#./###/.#.", 2),
    ("ONISASHI", "鬼刺し", "###/.#./.#.", 2),
    ("ONIKUDAKI", "鬼砕き", ".#./.#./###", 2),
    ("KUURETUZIN", "空烈陣", "##/#./##", 2),
    ("KAIRETUZIN", "海烈陣", "##/.#/##", 2),
    ("GOKURAKUGEKI", "極楽激", "#.#/###/.#.", 3),
    ("ZIGOKUGEKI", "地獄激", ".#./###/#.#", 3),
    ("KAMIOKURI", "神送り", "###/.#./###", 4),
    ("KAMIARE", "神荒れ", "#.#/###/#.#", 4),
    ("GEKKOUZAN", "月煌斬", "###/#.#/###", 5),
    ("URYUSEN", "ウリュウセン", "#./##/.#", 1.5),
    ("SARYUSEN", "サリュウセン", ".#/##/#.", 1.5),
    ("KUUZANGEKI", "クウザンゲキ", ".##/##./.##", 3),
    ("KAIZANGEKI", "カイザンゲキ", "##./.##/##.", 3),
    ("TENTOTU", "テントツ", "###/###/###", 6),
)
ATTRIBUTES = ("炎", "氷", "嵐", "聖", "魔")
# Published ability examples, not a one-to-one mapping from type to character.
# See SERVER.md for the source lists. Keep attribute-specific names out of generic presets.
SKILL_EXAMPLES = {
    0: "闇の刀", 1: "氷の旗印", 2: "風の衣",
    3: "・".join(color + "の召喚" for color in ATTRIBUTES),
    14: "炎の休息", 30: "炎の円陣・嵐の円陣・氷の円陣・魔の円陣",
    109: "ウォータームーブ", 112: "エンカウントダウン", 118: "アンロック・ブロンズ",
}
SKILL_NAMES = (
    "ダメージ強化",  # 0 DAMAGE_UP
    "被ダメージ軽減",  # 1 DAMAGE_DOWN
    "攻撃時回復",  # 2 ATTACK_RECOVERY
    "ブロック出現率上昇",  # 3 MASS_RATE_UP
    "戦術の達人",  # 4 LEADER_ATTACK_UP
    "戦略の達人",  # 5 LEADER_DAMAGE_DOWN
    "交渉の達人",  # 6 FRIEND_ATTACK_UP
    "だるまドロップ増加",  # 7 DARUMA_DROP_UP
    "訓練の達人",  # 8 ITEM_DROP_UP
    "商売の達人",  # 9 MONEY_DROP_UP
    "医学の達人",  # 10 RECOVERY_UP
    "斥候の達人",  # 11 TURN_ADDITION
    "密偵の達人",  # 12 BOSS_GET_UP
    "みかわしの衣",  # 13 DAMAGE_AVOID
    "ブロック出現率低下",  # 14 MASS_RATE_DOWN
    "全体ダメージ強化",  # 15 ALL_DAMAGE_UP
    "全体ダメージ軽減",  # 16 ALL_DAMAGE_DOWN
    "ダメージ無効",  # 17 DAMAGE_INV
    "ダメージ軽減・改",  # 18 DAMAGE_DOWN_2
    "種族特攻",  # 19 RACE_DAMAGE_UP
    "武者修行",  # 20 EXP_UP
    "討伐の達人",  # 21 TICKET_DROP_UP
    "背水の陣",  # 22 ADVERSITY
    "生存",  # 23 NOT_DEAD
    "なぎ払い",  # 24 ALL_ATTACK
    "操作時間延長",  # 25 MASS_TIME_UP
    "撹乱戦法",  # 26 TURN_ADD_ATTACK
    "二の太刀",  # 27 DOUBLE_ATTACK
    "必殺攻撃",  # 28 KILL_ATTACK
    "カウント一攻撃",  # 29 TURN_ATTACK_1
    "体力強化",  # 30 HP_UP
    "連鎖攻撃強化",  # 31 COMBO_DAMAGE_UP
    "属性攻撃強化",  # 32 ATTRIBUTE_DAMAGE_UP
    "必殺技強化",  # 33 SP_DAMAGE_UP
    "控え必殺技",  # 34 SP_SUB_MEMBER
    "カウント追加時強化",  # 35 TURN_ADD_DAMAGE_UP
    "全ブロック消去",  # 36 ALL_MASS_DELETE
    "反撃",  # 37 COUNTER
    "弱点特攻",  # 38 WEAKNESS_DAMAGE_UP
    "種族耐性",  # 39 RACE_DAMAGE_DOWN
    "遭遇率上昇",  # 40 ENCOUNT_RATE_UP
    "消去数攻撃強化",  # 41 MASS_DELETE_ATTACK_UP
    "金銭増加",  # 42 MONEY_UP
    "体力条件全体軽減",  # 43 ALL_DAMAGE_DOWN_HP
    "追撃全体化",  # 44 ATTACK_AFTER_ALL
    "体力条件生存",  # 45 NOT_DEAD_HP
    "体力条件回避",  # 46 DAMAGE_AVOID_HP
    "体力条件自身強化",  # 47 MY_ATTACK_UP_HP
    "未攻撃時軽減",  # 48 NO_ATK_DAMAGE_DOWN
    "連鎖時軽減",  # 49 COMBO_ATK_DAMAGE_DOWN
    "体力連動攻撃",  # 50 HP_ATTACK_UP
    "逆境攻撃",  # 51 ADVERSITY_DAMAGE_UP
    "体力割合攻撃強化",  # 52 HP_RATE_ATK_UP
    "体力割合防御強化",  # 53 HP_RATE_DEF_UP
    "カウント追加無効",  # 54 TURN_ADD_INVALID
    "ブロック増加無効",  # 55 MASS_UP_INVALID
    "ブロック減少無効",  # 56 MASS_DOWN_INVALID
    "必殺攻撃無効",  # 57 KILL_ATTACK_INVALID
    "異属性攻撃",  # 58 DIFFER_ATTRIBUTE_ATK
    "連続攻撃",  # 59 CONTINUOUS_ATTACK
    "少人数攻撃強化",  # 60 ATTACK_UP_MEMBER_LESS
    "消去数防御強化",  # 61 MASS_DELETE_DEF_UP
    "総大将・助っ人強化",  # 62 LEADER_FRIEND_ATTACK_UP
    "手数と消去数で攻撃強化",  # 63 MASS_TURN_DELETE_ATTACK_UP
    "仲間属性攻撃強化",  # 64 MEMBER_ATTRIBUTE_DAMAGE_UP
    "手数と消去数で防御強化",  # 65 MASS_TURN_DELETE_DEF_UP
    "属性ダメージ補正",  # 66 ATTRIBUTE_DAMAGE_RATE
    "手数と消去数で全体強化",  # 67 MTD_ATTACK_ALL_UP
    "ランダムカウント追加",  # 68 TURN_ADDITION_RANDOM
    "控え全員必殺技",  # 69 SP_ALL_SUB_MEMBER
    "最短カウント攻撃",  # 70 TURN_ATTACK_MIN
    "全体強化・改",  # 71 MTD_ATTACK_ALL_UP_S
    "カウント追加強化・改",  # 72 TURN_ADD_DAMAGE_UP_S
    "連鎖強化・改",  # 73 COMBO_DAMAGE_UP_S
    "属性強化・改",  # 74 ATTRIBUTE_DAMAGE_UP_S
    "能力値補正",  # 75 STATUS_CORRECT
    "能力値変換",  # 76 STATUS_CONVERSION
    "攻撃ブロック条件",  # 77 ATTACK_BLOCK_BET
    "条件達成攻撃",  # 78 SATISFACTION_ATTACK
    "連鎖ダメージ強化",  # 79 COMBO_DAMAGE_UP_NEW
    "あに玉ドロップ増加",  # 80 ANITAMA_DROP_UP
    "あに玉獲得強化",  # 81 ANITAMA_GET_UP
    "同時消去強化",  # 82 MASS_SAME_DELETE_ATKUP
    "分割消去強化",  # 83 MASS_DIVIDE_DELETE_ATKUP
    "回避成功時強化",  # 84 AVOID_SUCCESS_ATTACKUP
    "敵カウント連動強化",  # 85 TURN_MANY_ATTACKUP
    "必殺技条件拡張",  # 86 EXTENSION_SPECIALMOVES
    "あに玉獲得数追加",  # 87 ANITAMA_GET_PLUS
    "必殺技使用時強化",  # 88 USED_SPECIAL_ATTACKUP
    "未攻撃後の攻撃強化",  # 89 NO_ATTACK_NEXT_ATTACKUP
    "必殺技追加",  # 90 ADDITON_SPECIALMOVES
    "敵カウント操作",  # 91 ENEMY_TURN_MANIPULATE
    "能力無効",  # 92 INVALID_SKILL
    "敵ダメージ増加",  # 93 ENEMY_DAMAGE_UP
    "回復倍率強化",  # 94 RECOVERY_MULTIPLYING
    "連続攻撃数強化",  # 95 CNTATTACK_NUM_ATKUP
    "未消去時強化",  # 96 MASS_NODEL_ATKUP
    "能力値変化",  # 97 STATUS_CHANGED
    "会心ブロック",  # 98 MASS_CRITICAL_BLOCK
    "軽減と弱点強化",  # 99 DAMAGE_DOWN_AND_WEAKNESS_DAMAGE_UP
    "加護ドロップ増加",  # 100 GRACE_DROP_RATE_UP
    "強敵特攻",  # 101 TOUGH_ENEMY_DAMAGE_UP
    "総大将限定解放",  # 102 RELEASE_CONDITION_ONLY_LEADER
    "必殺形消去強化",  # 103 ATTACK_UP_ERASE_SPAT_BLOCK
    "消去連続攻撃",  # 104 CONTINUOUS_ATTACK_ERASED_BLOCK
    "連鎖連続攻撃",  # 105 CONTINUOUS_ATTACK_COMBO_BLOCK
    "回復ブロック攻撃強化",  # 106 LIFE_BLOCK_DAMAGE_UP
    "レベル連動攻撃",  # 107 LEVEL_DAMAGE_UP
    "ウォークプラス",  # 108 QUEST_STEP_BONUS
    "探索移動解放",  # 109 QUEST_MAKE_MOVABLE
    "ポイズンプロテクション",  # 110 QUEST_DAMAGE_FLOOR_POISON_INVALID
    "マグマプロテクション",  # 111 QUEST_DAMAGE_FLOOR_MAGMA_INVALID
    "探索遭遇率補正",  # 112 QUEST_ENCOUNT_ADJUST
    "探索自動回復",  # 113 QUEST_AUTO_RECOVER
    "探索ボス特攻",  # 114 QUEST_BOSS_DAMAGE_UP
    "反撃回復",  # 115 COUNTER_RECOVERY
    "探索アイテム増加",  # 116 QUEST_GET_ITEM_NUM_UP
    "ドロップ武将変更",  # 117 DROP_CHARA_CHANGE
    "探索開錠",  # 118 QUEST_UNLOCK_DOOR
    "総大将限定能力補正",  # 119 RELEASE_CONDITION_ONLY_LEADER_STATUS_CORRECT
    "すごろくエリア選択強化",  # 120 SUGOROKU_AREA_SELECT_UP
    "固定連続攻撃",  # 121 CONTINUOUS_FIXED_ATTACK
    "すごろくサイコロ弱化",  # 122 SUGOROKU_DICE_WEAK
    "強敵メダル強化",  # 123 TOUGH_ENEMY_DAMAGE_MEDAL_UP
    "手数消去全体倍率強化",  # 124 MTD_ATTACK_ALL_UP_MULTIPLE
    "部隊属性能力補正",  # 125 STATUS_CORRECT_TEAM_ATTRIBUTE
    "属性攻撃と操作時間強化",  # 126 ATTRIBUTE_DAMAGE_MASS_TIME_UP
)


def special_rules():
    return [{"symbol": symbol, "name": name, "shape": shape.split("/"), "rate": rate,
             "ids": list(range(index * 5 + 1, index * 5 + 6))}
            for index, (symbol, name, shape, rate) in enumerate(SPECIALS)]


# Exact legacy defaults only. The raw records remain editable in the management UI.
_OLD_SPECIALS = {(f"ローカル必殺 {i:02d}", f"Local special type {i:02d}.") for i in range(1, 21)}
_OLD_SKILLS = {
    ("Local block increase protection", "Prevents block increases."),
    ("Local block decrease protection", "Prevents block decreases."),
}


def display_special(param, attribute):
    geo = param["em_geo"]
    if ((param["em_spatname"], param["em_spatinst"]) not in _OLD_SPECIALS
            or not 1 <= geo <= len(SPECIALS) or attribute not in range(5)):
        return param
    _, name, shape, rate = SPECIALS[geo - 1]
    color = ATTRIBUTES[attribute]
    return {**param, "em_spatname": name,
            "em_spatinst": f"総大将・助っ人限定。{color}のブロック{shape.count('#')}個を図の形にそろえて全体攻撃。基本倍率×{rate:g}。"}


def display_skill(param):
    raw = param["em_cnattypeid"]
    if ((param["em_cnatname"], param["em_cnatinst"]) in _OLD_SKILLS
            and 1 <= raw <= len(SKILL_NAMES)):
        name = SKILL_NAMES[raw - 1]
        return {**param, "em_cnatname": name, "em_cnatinst": description(raw - 1)}
    return param


def description(index):
    return {
        0: "属性に応じて攻撃ダメージを増やす。",
        1: "属性に応じて受けるダメージを軽減する。",
        2: "攻撃時に体力を回復する。",
        3: "対象色のブロックの出現率を上げる。",
        4: "総大将の攻撃力を上げる。",
        5: "総大将が受けるダメージを軽減する。",
        6: "助っ人の攻撃力を上げる。",
        7: "だるまのドロップ率を上げる。",
        8: "アイテムのドロップ率を上げる。",
        9: "合戦で獲得する両を増やす。",
        10: "体力の回復量を増やす。",
        11: "敵の攻撃までのカウントを増やす。",
        12: "演習場でボスを獲得する確率を上げる。",
        13: "敵の攻撃を回避することがある。",
        14: "対象色のブロックの出現率を下げる。",
        20: "合戦で獲得する経験値を増やす。",
        21: "妖魔符のドロップ率を上げる。",
        22: "残り体力が少ないほど自分の攻撃力が上がる。",
        23: "致命的な攻撃を受けても生き残ることがある。",
        24: "自分の攻撃が敵全体に当たることがある。",
        26: "通常攻撃時に敵の攻撃カウントを増やすことがある。",
        27: "通常攻撃を二回行うことがある。",
        30: "体力の上限を上げる。",
        31: "連鎖に応じて与えるダメージを増やす。",
        33: "必殺技で与えるダメージを増やす。",
        37: "敵の攻撃に対して反撃する。",
        42: "合戦で獲得する両を増やす。",
        55: "ブロック増加を無効にする。",
        56: "ブロック減少を無効にする。",
        73: "連鎖数に応じて攻撃倍率が変化する。",
        74: "連鎖した属性数に応じて攻撃倍率が変化する。",
        95: "一定回数以上の連続攻撃で攻撃力が上がる。",
        103: "指定された必殺形を消した回数に応じて攻撃力が上がる。",
        106: "回復ブロックを一定数以上消すと攻撃力が上がる。",
        107: "自分と助っ人のユーザーレベルに応じて攻撃力が上がる。",
        108: "探索で歩数を補充するときに歩数を追加する。",
        110: "探索中の毒床のダメージを無効にする。",
        111: "探索中の溶岩床のダメージを無効にする。",
        112: "探索中の敵との遭遇率を調整する。",
        113: "探索中に体力を自動回復する。",
        118: "探索中に扉を開ける。",
    }.get(index, f"テスト用能力「{SKILL_NAMES[index]}」。発動条件と効果量は検証中。")


# Test compatibility settings, never used to calculate a second award or damage on the server.
def skill_preset(index):
    if type(index) is not int or index not in range(len(SKILL_NAMES)):
        raise ValueError("unknown skill type")
    values = dict.fromkeys(definition_fields.SKILL[4:], 1.0)
    values.update(em_cnattypeid=index + 1, em_cnat_pink=0, em_cnat_countup=0, em_cnat_ci=0)
    if index in (0, 1, 2, 3, 14, 15, 16, 18, 32, 33, 38, 126):
        factor = 0.9 if index in (1, 14, 16, 18) else 0.1 if index == 2 else 1.1
        for color in ("red", "blue", "green", "yellow", "purple"):
            values["em_cnat_" + color] = factor
    if index in (4, 62):
        values["em_cnat_leaderat"] = 1.1
    if index in (6, 62):
        values["em_cnat_friendat"] = 1.1
    if index == 5:
        values["em_cnat_leaderdf"] = 0.9
    if index in (7, 8, 9, 12):
        field = {7: "dropdaruma", 8: "dropitem", 9: "dropbox", 12: "bossget"}[index]
        values["em_cnat_" + field] = 1.1
    if index in (20, 42):
        values["em_cnat_cf"] = 1.1
    if index in (11, 26, 68, 91):
        values["em_cnat_countup"] = 1
    if index in (108, 112, 113):
        values["em_cnat_ci"] = 1 if index == 108 else 10
    # Test values. Distinct interpolation endpoints prevent a zero denominator.
    if index in (73, 74, 106, 107):
        start, end = {73: (2, 8), 74: (2, 5), 106: (3, 12), 107: (1, 100)}[index]
        upper = "em_cnat_countup" if index in (73, 74) else "em_cnat_dropbox"
        values.update(em_cnat_ci=start, em_cnat_cf=1.1, em_cnat_bossget=1.5)
        values[upper] = end
    if index in (95, 103):
        values.update(em_cnat_ci=1, em_cnat_cf=1.1)
        if index == 95:
            values["em_cnat_bossget"] = 0.0
    return values


AWAKE_THRESHOLDS = ("awake_skill_1", "awake_skill_2", "awake_skill_3")


def active_skills(param, level):
    """Test compatibility for assembling StockChara.skill from the four definitions."""
    base = param.get("em_cnat", {})
    result = [base] if base.get("em_cnattypeid", 0) in range(1, len(SKILL_NAMES) + 1) else []
    if type(level) is not int or level < 0:
        return result
    # Client detail priority at 0x66B34C. Zero is unconfigured in our template.
    for stage in (3, 2, 1):
        threshold = param.get(AWAKE_THRESHOLDS[stage - 1], 0)
        if 0 < threshold <= level:
            skill = param.get(f"em_cnat{stage + 1}", {})
            if skill.get("em_cnattypeid", 0) in range(1, len(SKILL_NAMES) + 1):
                # Keep the normal slot even when only the awakened skill is present.
                if not result:
                    result.append({**base, "em_cnattypeid": 10000})
                result.append(skill)
            break
    return result


def project_skills(character, source):
    """Refresh a response copy only. Battle triggers are evaluated by GameDirector."""
    param = character["param"]
    for field in (*AWAKE_THRESHOLDS, "awake_skill_change", "em_cnat", "em_cnat2", "em_cnat3", "em_cnat4"):
        if field in source:
            param[field] = copy.deepcopy(source[field])
    # Older saves may carry unrelated, opaque instance records in this field.
    existing = character.get("skill", [])
    if not isinstance(existing, list) or any(
            not isinstance(row, dict) or "em_cnattypeid" not in row for row in existing):
        return
    character["skill"] = copy.deepcopy(active_skills(param, character["awake_param"].get("lv", 0)))


# Test compatibility only. Use the strongest active ability per reward category.
_REWARD_FIELDS = {
    9: ("money", "em_cnat_dropbox"),
    12: ("boss", "em_cnat_bossget"),
    20: ("xp", "em_cnat_cf"),
    42: ("money", "em_cnat_cf"),
}


def party_abilities(tx, user, catalog):
    for member, level in tx.party_members(user):
        param = (catalog or {}).get(member, {}).get("param", {})
        for skill in active_skills(param, level):
            yield skill["em_cnattypeid"] - 1, skill, param


def quest_abilities(tx, user, catalog):
    """Test compatibility for the single exploration map. Never stack duplicate rates."""
    result = {"steps": 0, "reduce": [0, 0], "recover": 0, "encounter": 0}
    for index, skill, param in party_abilities(tx, user, catalog):
        if index in (110, 111):
            result["reduce"][index - 110] = 100
        elif index in (108, 112, 113):
            key = {108: "steps", 112: "encounter", 113: "recover"}[index]
            limit = 6 if index == 108 else 100
            result[key] = max(result[key], min(limit, skill["em_cnat_ci"]))
        elif index == 118 and "unlock" not in result:
            result["unlock"] = (param["em_name"], skill["em_cnatname"])
    return result


def reward_rates(tx, user, catalog):
    """Snapshot server-defined rates as integer basis points before the battle."""
    rates = {}
    for index, skill, _ in party_abilities(tx, user, catalog):
        rule = _REWARD_FIELDS.get(index)
        if rule:
            key, field = rule
            factor = skill[field]
            if 1 < factor <= 10:
                rates[key] = max(rates.get(key, 10000), round(factor * 10000))
    return rates


def rewards(run, money, xp):
    rates = run.get("skill_rates", {})
    return money * rates.get("money", 10000) // 10000, xp * rates.get("xp", 10000) // 10000


def boss_chance(rates, base):
    return min(1.0, base * rates.get("boss", 10000) / 10000)
