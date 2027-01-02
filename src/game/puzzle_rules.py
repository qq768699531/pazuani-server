"""Pazuani client types. Japanese labels and ordinary parameter presets are provisional data."""
# 法米通攻略可交叉核对技能名。FallInit (0x5290B4、0x5293E8) 对命色使用整数百分比，
# 其他颜色的增量与保留比例不能按同一单位填写。
# [资料来源](../../docs/SOURCES.md#剧情与技能)

import copy

from game import grace
from game.domain.formation import FORMATION_SLOTS
from game.skill_definitions import SKILLS


# GamePuzzle.CheckSpecialType (base shapes), GameDamageData._specialAttackDamageRate.
# Each slash starts a new row. Ratings exclude awakening and other battle modifiers.
# Japanese names 1–15: https://app.famitsu.com/20130214_128894/
# 18 and 19 appear on Racjin posters 6, 35 and 61. Readings 16, 17 and 20 remain provisional.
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
    ("KUUZANGEKI", "空斬激", ".##/##./.##", 3),
    ("KAIZANGEKI", "海斬激", "##./.##/##.", 3),
    ("TENTOTU", "天突", "###/###/###", 6),
)
ATTRIBUTES = ("炎", "氷", "嵐", "聖", "魔")
# Published ability examples, not a one-to-one mapping from type to character.
# Keep attribute-specific names out of generic presets.
SKILL_EXAMPLES = {
    0: "闇の刀", 1: "氷の旗印", 2: "風の衣",
    3: "・".join(color + "の召喚" for color in (*ATTRIBUTES, "命")),
    14: "炎の休息・命の休息", 30: "炎の円陣・嵐の円陣・氷の円陣・魔の円陣",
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


_FULLWIDTH_DIGITS = str.maketrans("0123456789", "０１２３４５６７８９")


def special_text(geo, attribute=None):
    if geo == 0:
        return "なし", ""
    _, name, _, rate = SPECIALS[geo - 1]
    # [原版面板](../../docs/VIDEO_923.md) 将基础威力与图标加成分开显示。
    percent = str(int(rate * 100)).translate(_FULLWIDTH_DIGITS)
    return name, f"全体攻撃を行い\n威力が{percent}％になる"


def legacy_special_text(geo, attribute=None):
    _, name, _, rate = SPECIALS[geo - 1]
    color = "同じ属性" if attribute is None else ATTRIBUTES[attribute]
    line_break = "" if attribute is None else "\n"
    return name, f"総大将・助っ人限定。{color}の陣形で敵全体を攻撃。{line_break}基本倍率×{rate:g}。"


# A character can override the default shape. Preserve manually edited text as a pair.
_DEFAULT_SPECIALS = {special_text(i) for i in range(1, len(SPECIALS) + 1)}
_DEFAULT_SPECIALS.update(legacy_special_text(i, attr) for i in range(1, len(SPECIALS) + 1)
                         for attr in (None, *range(len(ATTRIBUTES))))


def display_special(param, attribute):
    geo = param["em_geo"]
    prefix = "【生成】" if param["em_spatname"].startswith("【生成】") else ""
    pair = param["em_spatname"].removeprefix(prefix), param["em_spatinst"]
    if geo == 0 and pair == ("なし", "なし"):
        return {**param, "em_spatinst": ""}
    if (pair not in _DEFAULT_SPECIALS
            or not 1 <= geo <= len(SPECIALS) or attribute not in range(5)):
        return param
    name, description = special_text(geo, attribute)
    return {**param, "em_spatname": prefix + name, "em_spatinst": description}


# Short paraphrases of published effects. Other entries are provisional text.
# Famitsu 的必杀技报道只证明名称和部分效果，不能据此推出整套倍率。
_DESCRIPTIONS = {
    0: "対象属性の武将が与えるダメージを増やす。",
    1: "対象属性の敵から受けるダメージを減らす。",
    2: "対象属性の武将が攻撃すると体力が回復する。",
    3: "対象色のブロックの出現率を上げる。",
    4: "総大将の攻撃力を上げる。",
    5: "敵の総大将から受けるダメージを減らす。",
    6: "助っ人の攻撃力を上げる。",
    7: "だるまのドロップ率を上げる。",
    8: "進化素材がドロップしやすくなる。",
    9: "千両箱がドロップしやすくなる。",
    10: "体力の回復量を増やす。",
    11: "敵が最初に攻撃するまでのターンを延ばす。",
    12: "敵の総大将を捕獲しやすくなる。",
    13: "敵の攻撃を回避することがある。",
    14: "対象色のブロックの出現率を下げる。",
    15: "味方全員が与えるダメージを増やす。",
    16: "味方全体が受けるダメージを減らす。",
    17: "敵の攻撃によるダメージを無効にすることがある。",
    18: "敵から受けるダメージを減らす。",
    19: "特定の種族の敵に与えるダメージを増やす。",
    20: "合戦で獲得する経験値を増やす。",
    21: "妖魔符のドロップ率を上げる。",
    22: "残り体力が少ないほど自分の攻撃力が上がる。",
    23: "致命的な攻撃を受けても生き残ることがある。",
    24: "自分の攻撃が敵全体に当たることがある。",
    25: "ブロックを動かせる時間を延ばす。",
    26: "通常攻撃時に敵の攻撃カウントを増やすことがある。",
    27: "通常攻撃を二回行うことがある。",
    28: "対象属性の敵を一撃で倒すことがある。",
    29: "敵の攻撃カウントが残り1の時、自身の攻撃力が上がる。",
    30: "対象属性の武将の体力を増やす。",
    31: "連鎖に応じて与えるダメージを増やす。",
    32: "消したブロックの種類数が条件を満たすと味方全体の攻撃力が上がる。",
    33: "必殺技で与えるダメージを増やす。",
    34: "総大将でなくても自身の必殺技を発動できる。",
    35: "ターン経過で自身の攻撃力が上がる。",
    36: "盤面のブロックをすべて消す。",
    37: "敵の攻撃に対して反撃する。",
    38: "敵の弱点を突いたときのダメージを増やす。",
    39: "特定の種族の敵から受けるダメージを減らす。",
    40: "特定の敵との遭遇率が変わる。",
    41: "対象ブロックを同時に一定数以上消すと自身の攻撃力が上がる。",
    42: "合戦で獲得する両を増やす。",
    43: "残り体力が条件を満たすと味方全体の被ダメージを減らす。",
    44: "通常攻撃の後、敵全体に追撃することがある。",
    45: "体力が一定以上なら致命傷を受けても生き残る。",
    46: "残り体力に応じて敵の攻撃を回避することがある。",
    47: "残り体力が条件を満たすと自分の攻撃力が上がる。",
    48: "ブロックを消さないターンに受けるダメージを減らす。",
    49: "連鎖攻撃の後に受けるダメージを減らす。",
    50: "能力によるHPの増加量に応じて攻撃力が上がる。",
    51: "受けるダメージが増える代わりに、残りHPが少ないほど攻撃力が上がる。",
    52: "体力の残り割合に応じて攻撃力が上がる。",
    53: "体力の残り割合に応じて防御力が上がる。",
    54: "攻撃カウントを増やす効果を無効にする。",
    55: "ブロックを増やす効果を無効にする。",
    56: "ブロックを減らす効果を無効にする。",
    57: "敵の必殺攻撃を無効にする。",
    58: "異なる属性のブロックを消すと攻撃する。",
    59: "通常攻撃を続けて繰り出す。",
    60: "部隊の人数が少ないと攻撃力が上がる。",
    61: "対象ブロックを同時に一定数以上消すと受けるダメージが減る。",
    62: "総大将と助っ人の攻撃力が上がる。",
    63: "1ターンに対象ブロックを一定数以上消すと自身の攻撃力が上がる。",
    64: "部隊内の対象属性の武将が多いほど同属性の攻撃力が上がる。",
    65: "1ターンに対象ブロックを一定数以上消すと受けるダメージが減る。",
    66: "属性の相性に応じてダメージ倍率が変わる。",
    67: "1ターンに対象色のブロックを一定数以上消すと対象属性の攻撃力が上がる。",
    68: "戦闘開始時と毎ターン、敵の攻撃開始を遅らせることがある。",
    69: "総大将の時、味方全員が必殺技を使える。",
    70: "敵の攻撃カウントが少ないほど攻撃力が上がる。",
    71: "1ターンのブロック消去数に応じて味方全員の攻撃力が上がる。",
    72: "ターン経過で対象属性の攻撃力が上がる。",
    73: "連激数に応じて上限まで攻撃力が上がる。",
    74: "消したブロックの色数に応じて上限まで攻撃力が上がる。",
    75: "対象属性の武将のHP・攻撃力・回復力のうち、指定された能力値を補正する。",
    76: "部隊の回復力を自身または味方の攻撃力に加える。",
    77: "攻撃用ブロックの消去状況に応じて攻撃条件が変わる。",
    78: "自身や味方の攻撃が会心になることがある。",
    79: "連鎖数に応じてダメージが増える。",
    80: "あに玉がドロップしやすくなる。",
    81: "あに玉の獲得量が増える。",
    82: "対象ブロックの同時消去数に応じて上限まで攻撃力が上がる。",
    83: "1ターンの対象ブロックの合計消去数に応じて攻撃力が上がる。",
    84: "敵の攻撃を回避すると攻撃力が上がる。",
    85: "敵の攻撃カウントに応じて攻撃力が上がる。",
    86: "必殺技を発動できる条件が広がる。",
    87: "あに玉の獲得数に一定数を加える。",
    88: "必殺技を使うと攻撃力が上がる。",
    89: "攻撃しなかった次のターンに攻撃力が上がる。",
    90: "発動できる必殺技を追加する。",
    91: "敵が攻撃するまでのカウントを変える。",
    92: "敵の能力を無効にする。",
    93: "敵が与えるダメージが増える。",
    94: "体力回復時の倍率が上がる。",
    95: "一定回数以上の連続攻撃で攻撃力が上がる。",
    96: "指定色のブロックを消さないと攻撃力が上がる。",
    97: "戦闘開始時に能力値が変化する。",
    98: "会心ブロックを消すと会心攻撃が発生する。",
    99: "受けるダメージを減らし、弱点を突いたときのダメージを増やす。",
    100: "加護がドロップしやすくなる。",
    101: "強敵に与えるダメージを増やす。",
    102: "総大将限定の発動条件を解除する。",
    103: "指定された必殺形を消した回数に応じて攻撃力が上がる。",
    104: "消したブロックの数に応じて連続攻撃する。",
    105: "連鎖数に応じて連続攻撃する。",
    106: "回復ブロックを一定数以上消すと攻撃力が上がる。",
    107: "自分と助っ人のユーザーレベルに応じて攻撃力が上がる。",
    108: "探索で歩数を補充するときに歩数を追加する。",
    109: "探索中に特定の地形を通れるようになる。",
    110: "探索中の毒床のダメージを無効にする。",
    111: "探索中の溶岩床のダメージを無効にする。",
    112: "探索中の敵との遭遇率を調整する。",
    113: "探索中に体力を自動回復する。",
    114: "探索でボスに与えるダメージを増やす。",
    115: "反撃すると体力が回復する。",
    116: "探索で獲得するアイテムの数を増やす。",
    117: "ドロップする武将が変化する。",
    118: "探索中に扉を開ける。",
    119: "総大将限定の発動条件を解除し、能力値を補正する。",
    120: "すごろくで特定のエリアが選ばれやすくなる。",
    121: "決まった回数だけ連続で攻撃する。",
    122: "すごろくでサイコロの出目が小さくなる。",
    123: "強敵から獲得するメダルが増える。",
    124: "複数の対象色の合計消去数に応じて攻撃力が上がる。",
    125: "部隊内の属性の種類数に応じて能力値を補正する。",
    126: "属性攻撃のダメージを増やし、ブロックの操作時間を延ばす。",
}


def description(index):
    return _DESCRIPTIONS[index]


COLOR_FIELDS = tuple("em_cnat_" + color for color in ("red", "blue", "green", "yellow", "purple"))


AWAKE_THRESHOLDS = ("awake_skill_1", "awake_skill_2", "awake_skill_3")
NO_AWAKENING = 1000  # v63000 0x66B394 不显示此档。


def project_awakening(param, rules):
    # 旧图鉴号可能对应异名技能。按槽优先用同名图鉴记录，再查同名立绘记录。
    book = rules.get(("book", param.get("book_no")), {})
    model = rules.get(("model", param.get("model_id")), {})
    levels = []
    for i in range(1, 4):
        skill = param.get(f"em_cnat{i + 1}", {})
        rule = book.get(i)
        if not rule or rule[0] != skill.get("em_cnatname"):
            rule = model.get(i)
        levels.append(rule[1] if rule and skill.get("em_cnatname") == rule[0] else None)
    # 首槽明示 +0 时补齐空槽。旧图鉴错位造成的首槽缺失不能当作 +0。
    if levels[0] == 0 or (levels[0] is None and all(levels[1:])):
        levels = [NO_AWAKENING if n is None else n for n in levels]
    param.update(zip(AWAKE_THRESHOLDS, (n or 0 for n in levels)))


def _active_skill(skill):
    kind = skill.get("em_cnattypeid", 0)
    # PuzzleSkillType.COMBO_DAMAGE_UP (31, wire ID 32).
    # AttackDamageToEnemy 0x7A0024–0x7A004C multiplies both damage
    # components by cf once the combo reaches ci, even when both are zero.
    if kind == 32 and skill["em_cnat_cf"] <= 0:
        return False
    return kind in range(1, len(SKILL_NAMES) + 1)


def active_skills(param, level):
    """assembling StockChara.skill from the four definitions."""
    base = param.get("em_cnat", {})
    result = [base] if _active_skill(base) else []
    if type(level) is not int or level < 0:
        return result
    # Client detail priority at 0x66B34C. Only a complete schedule can start at +0.
    for stage in (3, 2, 1):
        threshold = param.get(AWAKE_THRESHOLDS[stage - 1], NO_AWAKENING)
        initial = stage == 1 and threshold == 0 and all(param.get(k, 0) > 0 for k in AWAKE_THRESHOLDS[1:])
        if not initial and not (0 < threshold < NO_AWAKENING and threshold <= level):
            continue
        skill = param.get(f"em_cnat{stage + 1}", {})
        if _active_skill(skill):
            # Keep the normal slot even when only the awakened skill is present.
            if not result:
                result.append({**base, "em_cnattypeid": 10000})
            result.append(skill)
        break
    return result


def project_skills(character, source):
    """Refresh a response copy only. Battle triggers are evaluated by GameDirector."""
    param = character["param"]
    for field in (*AWAKE_THRESHOLDS, "awake_skill_change", "em_spat", *SKILLS):
        if field in source:
            param[field] = copy.deepcopy(source[field])
    character["skill"] = copy.deepcopy(active_skills(param, character["awake_param"].get("lv", 0)))
    grace.project_skills(character)


# The strongest active effect applies except for stackable DARUMA_DROP_UP.
_REWARD_FIELDS = {
    7: ("daruma", "em_cnat_dropdaruma"),
    8: ("material", "em_cnat_dropitem"),
    9: ("money", "em_cnat_dropbox"),
    12: ("boss", "em_cnat_bossget"),
    20: ("xp", "em_cnat_cf"),
    42: ("money", "em_cnat_cf"),
    100: ("grace", "em_cnat_cf"),
    123: ("tough_medal", "em_cnat_bossget"),
}


def party_abilities(tx, user, catalog):
    for member, level in tx.party_members(user, FORMATION_SLOTS):
        param = (catalog or {}).get(member, {}).get("param", {})
        for skill in active_skills(param, level):
            yield skill["em_cnattypeid"] - 1, skill, param


def _reward_abilities(tx, user, catalog, ally_skills):
    for index, skill, _ in party_abilities(tx, user, catalog):
        yield index, skill
    # The battle composition projection already includes active awakening
    # and equipped grace skills of this exact ally instance.
    for skill in ally_skills:
        yield skill["em_cnattypeid"] - 1, skill
    for effect, rank in tx.party_grace_effects(user, FORMATION_SLOTS):
        skill = grace.reward_skill(effect, rank)
        if skill:
            yield effect - 1, skill


# 仅匹配当前猎场和掉落表的素材。未开设的限定遭遇不加入候选。
_HUNT_TARGETS = {
    "ちびねこ除け瓶": (1385, 1386, 1387, 1388, 1389),
    "色ねこ除け壷": (1381, 1382, 1383, 426, 1384),
    "4色のマタタビ粉": (1381, 1382, 1383, 1384),
    "赤と緑のマタタビ団子": (1381, 1383), "新年最初の運試し": (1381, 1383),
    "上級赤青緑のマタタビ粉": (3091, 3092, 3093), "上級金紫のマタタビ粉": (424, 3094),
    "赤のマタタビ粉": (1381,), "青のマタタビ粉": (1382,), "逮捕だ！ニャームコ": (425,),
    "一富士二鷹三たぬき": (788,), "黒たぬき寄せ盃": (791,),
    "金太鼓寄せ鈴": (2883,), "憧れのシショウ＋": (5071,),
    "銅星たぬき除け提灯": (1748,), "銀星たぬき寄せ鐘": (1749,),
    "金星たぬき寄せ大鐘": (1750,),
    "ねこ除け水桶": (425, 426), "金ねこ除け壷": (426,), "銀ねこ除け壷": (425,),
    "金のマタタビ粉": (426,), "銀のマタタビ粉": (425,), "たぬき寄せ土鍋": (788,),
    "銀たぬき寄せ徳利": (789,), "金たぬき寄せ団栗": (790,), "銅たぬき除け鉄鍋": (788,),
    "銀たぬき除け鉄鍋": (789,), "銅銀たぬき除け鉄鍋": (788, 789),
}
_DROP_CHANGES = {
    "紫ねこ金塗り筆": (1384, 790),
    "銅たぬき磨き銀布": (788, 789), "銅たぬき磨き金布": (788, 790),
    "銀たぬき磨き金布": (789, 790), "銀たぬき磨き黒布": (789, 791),
    "赤ねこ銀塗り筆": (1381, 425), "青ねこ銀塗り筆": (1382, 425), "金ねこ銀塗り筆": (426, 425),
}


def _hunt_bonus(rates, index, skill):
    name, _, suffix = skill.get("em_cnatname", "").partition("LV")
    rank = min(10, int(suffix)) if suffix.isdecimal() else 1
    # 拟定每级调整 10% 相对权重、5 个百分点转换率，同效果只取最高档。
    if (index, name) in ((21, "討伐の達人"), (80, "あに玉集めの達人")):
        key = "ticket" if index == 21 else "orb"
        rates[key] = max(rates.get(key, 0), 10000 + rank * 1000)
    elif index == 81 and name == "あに玉集めの名人":
        rates["orb_count"] = max(rates.get("orb_count", 0), rank)
    elif index == 40:
        if name in ("炎＋の出会い", "氷＋との出会い", "魔＋の出会い"):
            key = "plus" + name[0]
            rates[key] = max(rates.get(key, 0), rank * 10)
        for char in _HUNT_TARGETS.get(name, ()):
            key = ("avoid" if "除け" in name else "attract") + str(char)
            rates[key] = max(rates.get(key, 0), rank * 10)
    elif index == 120 and name == "周遊の縁・たぬき":
        rates["tanuki"] = max(rates.get("tanuki", 0), rank * 10)
    elif index == 117 and name in _DROP_CHANGES:
        char, target = _DROP_CHANGES[name]
        key = f"convert{char}_{target}"
        rates[key] = max(rates.get(key, 0), rank * 5)


def reward_rates(tx, user, catalog, *, ally_skills=()):
    """Snapshot server-defined rates as integer basis points before the battle."""
    rates = {}
    for index, skill in _reward_abilities(tx, user, catalog, ally_skills):
        if index in (21, 40, 80, 81, 117, 120):
            _hunt_bonus(rates, index, skill)
        rule = _REWARD_FIELDS.get(index)
        if rule:
            key, field = rule
            factor = skill[field]
            if 1 < factor <= 10:
                current = rates.get(key, 10000)
                value = round(factor * 10000)
                # Famitsu (2013) and a 2024 board run report multiple
                # recruit skills. Add their bonuses, not the base rate.
                rates[key] = current + value - 10000 if key == "daruma" else max(current, value)
    return rates


def rewards(run, money, xp):
    rates = run.get("skill_rates", {})
    return money * rates.get("money", 10000) // 10000, xp * rates.get("xp", 10000) // 10000


def boss_chance(rates, base):
    return min(1.0, base * rates.get("boss", 10000) / 10000)
