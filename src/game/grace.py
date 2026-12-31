"""Grace selection in v63000."""
# GlobalWork.IsFox (0x731C20) 按武将 ID 识别狐狸。普通抽到的同种狐狸可能没有可安装效果。
# [资料来源](../../docs/SOURCES.md#编队与养成)
import secrets
from itertools import permutations

from database import definition_fields
from game import character_inventory

FOX_IDS = (4039, 4040, 4041)
_OFFER = "grace.offer"
# Client skill type (one-based), Japanese name and description. The rank scale and
# em_grace_id allocation are project rules.
_EFFECTS = {
    "summon": (4, "{attr}の召喚", "{attr}ブロックの出現率が上昇する。"),
    "rest": (15, "{attr}の休息", "{attr}ブロックの出現率が低下する。"),
    "life_summon": (4, "命の召喚", "命ブロックの出現率が上昇する。"),
    "life_rest": (15, "命の休息", "命ブロックの出現率が低下する。"),
    "scout": (12, "斥候の達人", "敵の最初の攻撃を{turns}ターン遅らせる。"),
    "health": (31, "{attr}の円陣", "{attr}属性の武将の体力が上昇する。"),
    "robe": (3, "{attr}の衣", "{attr}属性で攻撃した時に体力を回復する。"),
    "special": (34, "必殺技の達人", "必殺技で与えるダメージが増加する。"),
    "combo": (80, "四八式・{attr}連撃", "４～８連鎖で{attr}属性の攻撃を強化する。"),
    "erase": (42, "{attr}消しの名人", "{attr}ブロックを１０個以上消すと自身の攻撃を強化する。"),
    "recruit": (8, "登用の達人", "だるまのドロップ率が上昇する。"),
    "training": (9, "訓練の達人", "進化素材のドロップ率が上昇する。"),
    "spy": (13, "密偵の達人", "敵総大将を仲間にする抽選の発生率が上昇する。"),
    "xp": (21, "武者修行", "合戦で得られる経験値が増加する。"),
    "chain": (26, "連鎖の達人", "ブロックを動かせる時間が延びる。"),
    "recovery": (95, "回復量上昇", "体力の回復量が増加する。"),
    "failed_scout": (92, "斥候失敗", "敵の最初の攻撃が{advance}ターン早まる。"),
    "attack": (98, "攻撃力上昇", "自身の攻撃力が上昇する。"),
    "counter": (38, "反撃の名人", "攻撃を受けた時、一定の確率で反撃する。"),
    "dodge": (14, "飛天の衣", "一定の確率で敵の攻撃を回避する。"),
    "double": (28, "二の太刀", "通常攻撃後に一定の確率でもう一度攻撃する。"),
    "disrupt": (27, "撹乱戦法", "攻撃時に一定の確率で敵の攻撃を１ターン遅らせる。"),
    "force": (51, "理力・{attr}", "味方の体力が高いほど{attr}属性の攻撃が強くなる。"),
}
_KINDS = tuple(_EFFECTS)
_REWARD_FIELDS = {8: "em_cnat_dropdaruma", 9: "em_cnat_dropitem", 13: "em_cnat_bossget", 21: "em_cnat_cf"}


def _turns(rank):
    return max(1, rank - 9)


def _advance(rank):
    return (rank + 3) // 4


def ability(icon_id, rank, *, kind="summon"):
    from game.puzzle_rules import ATTRIBUTES
    if (type(icon_id) is not int or not 1 <= icon_id <= len(ATTRIBUTES)
            or type(rank) is not int or not 1 <= rank <= 12 or kind not in _EFFECTS):
        raise ValueError("invalid grace ability")
    effect, name, description = _EFFECTS[kind]
    # Only five textures exist. Life uses the fifth, with its own distinct effect ID.
    if kind.startswith("life_"):
        color, icon_id = 6, 5
    elif "{attr}" not in name:
        color, icon_id = 0, 1
    else:
        color = icon_id
    attr = ATTRIBUTES[icon_id - 1]
    return dict(em_grace_id=effect * 1000 + color * 100 + rank,
                em_icon_id=icon_id, em_rarity=rank, em_effect_id=effect,
                em_name=f"{name.format(attr=attr)}{rank}段",
                em_explain=description.format(attr=attr, turns=_turns(rank), advance=_advance(rank)))


def roll_ability(icon_id, rank):
    return ability(icon_id, rank, kind=_KINDS[secrets.randbelow(len(_KINDS))])


def reward_skill(effect, rank):
    """Use the same multiplier for the client and the persisted battle roll."""
    if effect in _REWARD_FIELDS:
        return {_REWARD_FIELDS[effect]: (100 + rank) / 100}


def _color_skill(skill, effect, rank, color):
    from game.puzzle_rules import COLOR_FIELDS
    # Pink uses integer percentage points, the five attack colors use doubles.
    if effect in (15, 31, 42, 51):
        skill.update(dict.fromkeys(COLOR_FIELDS, 1.0))
    if effect == 15:
        skill["em_cnat_pink"] = 100
    if color == 6 and effect in (4, 15):
        skill["em_cnat_pink"] = rank if effect == 4 else 100 - rank
        return
    if not 1 <= color <= len(COLOR_FIELDS):
        raise ValueError("invalid grace color")
    field = COLOR_FIELDS[color - 1]
    if effect == 80:
        skill[field] = 1.0
        skill.update(em_cnat_ci=4, em_cnat_leaderat=8.0, em_cnat_countup=2,
                     em_cnat_cf=rank / 100, em_cnat_bossget=rank * 2 / 100)
    elif effect == 42:
        skill.update(em_cnat_ci=10)
        skill[field] = (100 + rank * 3) / 100
    elif effect in (31, 51):
        skill[field] = (100 + rank) / 100
        if effect == 51:
            skill.update(em_cnat_ci=100, em_cnat_cf=rank / 10000)
    else:
        skill[field] = (100 - rank if effect == 15 else rank) / 100


def _skill(item):
    from game.puzzle_rules import COLOR_FIELDS
    effect = item["em_effect_id"]
    rank = item["em_rarity"]
    skill = dict.fromkeys(definition_fields.SKILL, 0)
    skill.update(em_cnatname=item["em_name"], em_cnatinst=item["em_explain"], em_cnattypeid=effect)
    if effect in (3, 4, 15, 31, 42, 51, 80):
        _color_skill(skill, effect, rank, item["em_grace_id"] // 100 % 10)
    elif effect in _REWARD_FIELDS:
        skill.update(reward_skill(effect, rank))
    elif effect in (34, 95):
        skill["em_cnat_cf"] = (100 + rank) / 100
    elif effect == 12:
        skill["em_cnat_countup"] = _turns(rank)
    elif effect == 14:
        skill["em_cnat_leaderdf"] = rank / 100
    elif effect == 26:
        skill["em_cnat_cf"] = rank / 100
    elif effect == 27:
        # AttackDamageToEnemy repurposes the three drop fields for initial rate,
        # decay per successful activation, and minimum rate (0x7A0164–0x7A0190).
        skill.update(em_cnat_ci=1, em_cnat_dropdaruma=3 * rank / 100,
                     em_cnat_dropitem=rank / 200, em_cnat_dropbox=rank / 200)
    elif effect == 28:
        skill["em_cnat_cf"] = rank * 2 / 100
    elif effect == 38:
        skill.update(em_cnat_ci=rank * 2, em_cnat_cf=1.0)
    elif effect == 98:
        # 0x78AFA8–0x78B05C uses dropitem as a gate and bossget as a fraction
        # of this character's attackPoint, added after team-wide corrections.
        skill.update(em_cnat_dropitem=1.0, em_cnat_bossget=rank / 100)
    elif effect == 92:
        # GamePuzzle 0x52542C–0x525514 subtracts countup when leaderat is positive.
        skill.update(em_cnat_countup=_advance(rank), em_cnat_leaderat=1.0)
        skill.update(dict.fromkeys(COLOR_FIELDS, 1.0))
    else:
        raise ValueError("unknown grace effect")
    return skill


def project_skills(character):
    """Append to a freshly projected skill array, never to the saved instance."""
    equipped = [g for g in character.get("grace", ()) if g["em_grace_id"] >= 0]
    if equipped:
        # FallInit stops scanning at type 10000, even if more skills follow.
        character["skill"] = [s for s in character["skill"] if s["em_cnattypeid"] != 10000]
        character["skill"].extend(_skill(g) for g in equipped)


def _target(unit):
    return dict(char=unit["char_id"], serial=unit["serial_no"],
                slots=unit["grace_num"], previous=unit["grace"])


def offer(tx, user, char_id, serial_no, options):
    """Replace the previous choice inside the same transaction as battle clear."""
    pending = None
    if options and char_id not in FOX_IDS:
        unit = character_inventory.stock_instance(tx, user, char_id, serial_no)
        if unit and unit["grace_num"]:
            pending = dict(target=_target(unit), options=options)
    tx.store(user, _OFFER, pending)
    return options if pending else []


def _foxes(inv, user, unit, data):
    sources = {}
    for n in ("1", "2"):
        key = data.get("fox_chara_id" + n), data.get("fox_chara_serial_no" + n)
        if any(type(i) is not int or not -1 <= i < 2**31 for i in key):
            raise ValueError("invalid fox identity")
        if key == (-1, -1):
            continue
        if -1 in key or key in sources or key == (unit["char_id"], unit["serial_no"]):
            raise ValueError("invalid materials")
        source = character_inventory.stock_instance(inv, user, *key)
        if key[0] in FOX_IDS and source and source["favorites"]:
            raise character_inventory.FavoriteError("favorite fox")
        if (key[0] not in FOX_IDS or not source
                or inv.in_formation(user, *key)
                or key == (inv.starter_character(user)[0], 0)):
            raise LookupError("protected or missing fox")
        sources[key] = source["grace"]
    if not sources:
        raise LookupError("no fox selected")
    return sources


def _select(ids, current, required):
    # Each selected fox must supply exactly one slot. At most two slots exist.
    for positions in permutations(range(len(ids)), len(required)):
        selected = [None] * len(ids)
        remaining = current.copy()
        for pos, options in zip(positions, required):
            selected[pos] = next((g for g in options if g["em_grace_id"] == ids[pos]), None)
        for pos, i in enumerate(ids):
            if pos not in positions:
                item = next((g for g in remaining if g["em_grace_id"] == i), None)
                if item:
                    remaining.remove(item)
                    selected[pos] = item
        if all(selected):
            return selected
    raise LookupError("unavailable grace selection")


def equip(tx, user, unit, action, data, ids, catalog):
    if any(type(i) is not int or not -1 <= i < 2**31 for i in ids):
        raise ValueError("invalid grace id")
    if len(ids) != unit["grace_num"] or len(ids) > 2:
        raise LookupError("invalid grace slot count")
    chosen = [i for i in ids if i >= 0]
    if ids != chosen + [-1] * (len(ids) - len(chosen)):
        raise ValueError("empty slots must be last")
    current = unit["grace"]
    if len(chosen) < len(current):
        raise LookupError("cannot discard a grace without replacement")
    target = _target(unit)
    pending = tx.snapshot(user, _OFFER)
    matches = pending and pending["target"] == target
    if action == "grace_hoju_synthesis":
        foxes = _foxes(tx, user, unit, data)
        unit["grace"] = _select(chosen, current, foxes.values())
        for key in foxes:
            tx.delete_character(user, *key)
        # 玩家武将长图「加护宝珠合成」：黑→金→银，银狐才耗尽。新序号防止旧请求重复使用。
        grants = character_inventory.GrantBatch(tx, user, catalog)
        for (char, _), effects in foxes.items():
            if char != FOX_IDS[0]:
                lower = FOX_IDS[FOX_IDS.index(char) - 1]
                fox = grants.grant(lower, level=1)
                fox.update(grace_num=1, grace=effects)
                tx.update_character(user, lower, fox["serial_no"], character_inventory.encode_character(fox))
    else:
        available = current + pending["options"] if matches else current
        unit["grace"] = _select(chosen, available, ())
    if matches:
        tx.store(user, _OFFER, None)
