"""多类型抽取实现，规则和概率均不代表原版服务。"""
# 卡池名单按时期和形态核对。混合不同期别及等权是项目约定，不能由画师发帖推出原服权重。
# [资料来源](../../docs/SOURCES.md#赠礼与抽取)

import random

from game import character_inventory
from game import character_definitions
from game import character_synthesis
from game import grace, draw_settings
import database.character
import database.gacha
import database.gift_store
from game import stock_actions
from game import wallet
from game.domain import synthesis
from game import numeric_rules
from game import puzzle_rules
from game import server_clock
from game import shop_limits
from game.domain.gacha import RequestConflict, allocate_serials, validate_draw

MAX_INVENTORY = character_inventory.MAX_INT


# v63000 EGachaId 与 GACHA_TYPE 分属不同线路。批量数量及消耗为项目规则。
CAMPAIGN = {
    32: ("box", 1), 999996: ("box", 10),
    16: ("gold", 1), 999999: ("gold", 10),
    17: ("silver", 1), 999998: ("silver", 10),
    24: ("black", 1), 999997: ("black", 10), 25: ("wonder", 1),
    33: ("limited_friend", 1), 999995: ("limited_friend", 10),
}
# 页签、每次发放数量、可替代订单的道具。
BILL_TABS = {
    group: (kind, count, database.gacha.REQUEST_COSTS[kind].item)
    for group, kind, count in ((3, "rare", 1), (5, "rare_10", 10), (26, "absolute", 1),
                               (28, "sengoku", 1), (30, "sengoku10", 10))
}
TICKETS = {kind: item for kind, _, item in BILL_TABS.values() if item}
STEP_KEYS = (25, 26, 27)


def published_pool(kind):
    """Pools served through the v63000 general draw page and campaign action."""
    return (kind in database.gacha.UNIT_COSTS or kind in TICKETS
            or kind == "box" or database.gacha.is_step(kind))


def step_kind(group):
    if type(group) is not int or not 1 <= group < 2**31:
        raise LookupError("invalid step-up group")
    return "stepup" if group == 1 else f"stepup{group}"


def steps(configs):
    groups = ((database.gacha.step_number(k), k) for k in configs if database.gacha.is_step(k))
    return dict(sorted(groups))


# 待核实候选，按武将 ID 匹配，星级用于排除未导入资料的占位定义。
# 待核实素材名单。普通五色强化猫可在两个活动池中分别获得。
_COLOR_CATS = {1381: 5, 1382: 5, 1383: 5, 426: 5, 1384: 5}
GUIDE_POOLS = {
    "medal": {
        **_COLOR_CATS,
        1385: 3, 1386: 3, 1387: 3, 1388: 3, 1389: 3,  # 五色ちびねこ
        425: 4,  # 銀ねこ
        788: 4, 789: 5,  # 銅・銀たぬき
    },
    "tough_medal": {
        **_COLOR_CATS,
        3091: 6, 3092: 6, 3093: 6, 424: 6, 3094: 6,  # 五色上級ねこ
        789: 5, 790: 6, 791: 7,  # 銀・金・黒たぬき
    },
    "rare": {
        146: 4,  # 山県昌景
        153: 4,  # 柿崎景家
        160: 4,  # 鬼庭綱元
        168: 4,  # 丹羽長秀
        176: 4,  # 加藤清正
        185: 4,  # 服部半蔵
        144: 5,  # 飯富虎昌
        151: 5,  # 宇佐美定満
        159: 5,  # 片倉景綱
        166: 5,  # 柴田勝家
        171: 5,  # 羽柴秀吉
        183: 5,  # 井伊直政
        172: 6,  # 関白・豊臣秀吉
        182: 6,  # 本多忠勝
    },
    "friend": {
        1: 3,  # 慶次郎
        5: 3,  # 弁丸
        9: 3,  # 五右衛門
        13: 3,  # 茶々
        17: 3,  # 風魔忍者
    },
    "black": {
        4: 6,  # 炎槍・前田慶次
        8: 6,  # 名将・真田幸村
        12: 6,  # 大盗賊・石川五右衛門
        16: 6,  # 救世済民・顕如
        20: 6,  # 五代目風魔小太郎
        871: 6,  # 濃姫
    },
    "gold": {
        1038: 6,  # 大友宗麟＋
        142: 5,  # 武田信玄
        149: 5,  # 上杉謙信
        156: 5,  # 伊達政宗
        163: 5,  # 織田信長
        179: 5,  # 徳川家康
    },
    "silver": {
        152: 5,  # 直江兼続
        175: 5,  # 石田三成
        474: 5,  # 明智光秀
        828: 5,  # 浅井長政
        831: 5,  # お市
        1002: 5,  # 毛利元就
    },
    "wonder": {
        1664: 6,  # 朱雀
        1666: 6,  # 青龍
        1668: 6,  # 白虎
        1670: 6,  # 麒麟
        1672: 6,  # 玄武
        200015: 7,  # ジョカ・炎
        200016: 7,  # ジョカ・氷
        200017: 7,  # ジョカ・嵐
        200018: 7,  # ジョカ・聖
        200019: 7,  # ジョカ・魔
        200029: 7,  # 八岐大蛇・炎
        200030: 7,  # 八岐大蛇・氷
        200031: 7,  # 八岐大蛇・嵐
        200032: 7,  # 八岐大蛇・聖
        200033: 7,  # 八岐大蛇・魔
    },
}


SENGOKU_ROSTER = {7993: 5, 8220: 5, 8221: 6, 8900: 7, 9190: 6, 9220: 6, 9221: 7}
STEPUP_ROSTER = {7239: 7, 8800: 7, 9171: 7, 9491: 7, 9495: 5, 9496: 6, 9497: 7, 9547: 7}
CAMPAIGN_BOSSES = {142: 5, 149: 5, 156: 5, 163: 5}
_INITIAL_TABS = {
    "friend": ("フレンドガチャ", "１日１回無料"),
    "black": ("黒ガチャ", "黒の巻物"),
    "gold": ("金ガチャ", "金の巻物"),
    "silver": ("銀ガチャ", "銀の巻物"),
    "wonder": ("不可思議ガチャ", "不可思議な神符"),
    "tough_medal": ("強敵幻玉ガチャ", "強敵幻玉で強化・覚醒用武将を獲得"),
    "rare": ("レアガチャ", "召集令状または無料で１回"),
    "rare_10": ("10連レアガチャ", "10回＋１回、★５武将１体確定"),
    "sengoku": ("戦国ガチャ", "戦国絵巻または無料で３連"),
    "sengoku10": ("１０連戦国ガチャ", "10回＋１回"),
    "stepup": ("ステップアップガチャ", "３回目は最高レア。毎回ダルマの鍵１個付き"),
    "boss": ("総大将ガチャ", "初回無料"),
}


def seed_guide_pools(db, catalog, *, startup=False):
    """首次建库发布已核对的常驻名单。单独导入候选不改变开关。"""
    available = set(pool_ids(catalog))
    complete = {}
    rosters = dict(GUIDE_POOLS)
    if startup:
        # Only the verified forms are part of the starter pools. The larger
        # historical guide rosters remain available for separate review.
        rosters.update(black={i: 6 for i in (4, 8, 12, 16, 20)},
                       gold={**CAMPAIGN_BOSSES, 179: 5}, silver={i: 5 for i in (152, 175, 474)},
                       boss=CAMPAIGN_BOSSES, sengoku=SENGOKU_ROSTER, sengoku10=SENGOKU_ROSTER,
                       stepup=STEPUP_ROSTER)
    for kind, roster in rosters.items():
        if all(key in available and catalog[key].get("star_level") == stars
               for key, stars in roster.items()):
            complete[kind] = roster
    if complete:
        draw_settings.seed_rosters(db, complete, open_tabs=_INITIAL_TABS if startup else None)


class MissingTicket(LookupError):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def validate_stepup(data, *, use_item):
    group, real = data.get("gacha_id"), data.get("real_gacha_id")
    if type(group) is not int or type(real) is not int or group != real or not 1 <= group < 2**31:
        raise LookupError("unknown step-up pool")
    if data.get("isUseItem") is not use_item or data.get("select_stepup") is not True:
        raise LookupError("inconsistent step-up request")


def initialize(db):
    return database.gacha.initialize_gacha(db)


def visible_configs(tx, catalog, now):
    configs = {key: row for key, row in tx.draw_configs().items() if published_pool(key)}
    for kind, config in configs.items():
        if config.is_open(now) and not configured_pool(tx, catalog, kind)[0]:
            configs[kind] = config._replace(enabled=0)
    return configs


def parameters(db, configs=None, now=None):
    # 参数接口按玩家状态、可用定义和开放时间补全页签。
    unavailable = {
        "num": 0, "title": "利用不可", "txt": "未対応",
        "defCost": 1, "nowCost": 1, "campaignTimer": 0,
        "pictureName": "", "start_date": 0, "end_date": 0, "numExec": 0,
    }
    if configs is None:
        configs = database.gacha.configs(db)
    now = server_clock.unix_seconds() if now is None else now
    config = configs.get("friend", database.gacha.DrawConfig("休止中", "", None, None, 0))
    friend = {
        **unavailable, "title": config.title, "txt": config.description if config.is_open(now) else "休止中",
        "start_date": config.starts_at or 0, "end_date": config.ends_at or 0,
        "defCost": 0, "nowCost": 0,
        "lunch": False, "limited": 0, "maturi_txt": "",
    }
    # `rare` and `rare_10` are original gacha tab keys, unrelated to character stars.
    return {
        "friend": friend, "rare": None, "rare_10": None,
        "gold": unavailable.copy(), "silver": unavailable.copy(),
        "black": unavailable.copy(), "wonder": unavailable.copy(),
        "stepup": None, "absolute": None, "sengoku": None, "sengoku10": None,
        "box": {**unavailable, "boxReset": 0, "numRemain": 0, "soldOut": 1,
                "boxMode": 0, "medalName": ""},
        "gachaPossible": any(c.is_open(now) for c in configs.values()),
    }


def pool_ids(catalog):
    return [key for key, row in (catalog or {}).items()
            if key > 0 and not row.get("resource_only") and row.get("model_id", 0) > 0
            and "param" in row and "awake_param" in row]


def eligible_ids(catalog, kind):
    keys = pool_ids(catalog)
    if database.gacha.is_step(kind):
        return [key for key in keys if catalog[key]["param"]["rarity_id"] > 0]
    return keys


class BossUnavailable(LookupError):
    """A signed business error that identifies the missing Boss configuration."""


def boss_free(tx, user, target):
    # Racjin's FAQ confirms a first free draw. We scope it per player and
    # campaign commander, independently of the player's current capture.
    return not tx.value(user, f"boss.draw.{target}")


# MyPageBossGet 第 1326 行按 boss_get 分支。未抽中仍可查报价，首次免费资格另计。
def capture_for(tx, user, target, area, *, level=None, receipt=None):
    capture = tx.snapshot(user, "battle.capture")
    # Other operator-configured pools have no campaign capture requirement.
    if target not in CAMPAIGN_BOSSES and (not capture or capture["char"] != target):
        return None
    if not capture or capture["char"] != target or not capture.get("key"):
        raise BossUnavailable("No matching campaign capture")
    if receipt is not None:
        if capture.get("order") != receipt:
            raise BossUnavailable("Capture does not match order")
    elif type(area) is not int or capture["area"] != area:
        raise BossUnavailable("Capture does not match area")
    if level is not None and (type(level) is not int or capture["level"] != level):
        raise BossUnavailable("Capture does not match level")
    return capture


def boss_panel(db, user, catalog, target, area):
    with database.gacha.boss_panel_configuration(db, user) as (tx, configuration):
        price, stock, _, _ = _boss_pool(configuration, catalog, target, server_clock.unix_seconds())
        if capture_for(tx, user, target, area) and boss_free(tx, user, target):
            price = 0
    return dict(cost=price, stock=stock, web_page_view_chara_id=target)


def boss_pool(tx, catalog, target, now):
    return _boss_pool(tx.boss_configuration(), catalog, target, now)


def _boss_pool(configuration, catalog, target, now):
    config, weights, (price, stock) = configuration
    if price is None or stock is None:
        raise BossUnavailable("Boss price or stock not configured")
    if not config or not config.is_open(now):
        raise BossUnavailable("Boss pool closed")
    pool, weights = _eligible_pool(weights, catalog, "boss")
    if target not in pool:
        raise BossUnavailable("Boss target unavailable")
    return price, stock, pool, weights


def configured_pool(tx, catalog, kind):
    """项目规则。面板、订单及发放共用资格筛选，不改变其他玩法的候选集。"""
    if database.gacha.is_step(kind):
        # The selector lists the entire three-step cycle. Advertising a
        # partial cycle also lets an old panel spend a ticket on step one.
        items = database.gift_store.items(tx.definition_connection())
        if any(key not in items or items[key][0] != key or not items[key][1].strip()
               for key in STEP_KEYS):
            return [], {}
    return _eligible_pool(tx.draw_weights(kind), catalog, kind)


def guaranteed_pool(catalog, kind, pool):
    """Applicable only to the conditional 11th result or the third step."""
    if kind == "rare_10":
        return [key for key in pool if catalog[key]["star_level"] == 5]
    if database.gacha.is_step(kind):
        best = max(catalog[key]["param"]["rarity_id"] for key in pool)
        return [key for key in pool if catalog[key]["param"]["rarity_id"] == best]
    raise ValueError("draw has no guaranteed result")


def _eligible_pool(configured, catalog, kind):
    if not configured:
        return [], {}
    keys = [key for key in eligible_ids(catalog, kind) if key in configured]
    if kind == "rare_10" and not guaranteed_pool(catalog, kind, keys):
        return [], {}
    if database.gacha.is_step(kind):
        keys = sorted(keys, key=lambda key: (-catalog[key]["param"]["rarity_id"], key))
    return keys, configured


# 三种面板共用 box，客户端用 boxMode 与 boxReset 决定自动开关或补充按钮。
def active_panel_kind(configs, now):
    return next((kind for kind in database.gacha.SHARED_PANEL_KINDS
                 if kind in configs and configs[kind].is_open(now)), None)


def box_pool(tx, catalog, user):
    # 已开启的箱子保留原顺序，仅移除已不可用的定义；重置后采用新名单。
    candidates, _ = configured_pool(tx, catalog, "box")
    box = tx.snapshot(user, "box")
    if box is None or not candidates:
        return candidates, False
    valid = set(pool_ids(catalog))
    return [key for key in box if key in valid], True


class GrantBatch:
    """One player, one transaction, consecutive grants without intervening removals."""

    def __init__(self, transaction, user, catalog):
        self.tx = transaction
        self.user = user
        self.catalog = catalog
        self.initial = None
        self.progression = None
        self.last = {}
        self.grace = {}
        self.total = 0

    def grant(self, char, *, level=None):
        row = (self.catalog or {}).get(char)
        if not row or row.get("resource_only") or row.get("model_id", 0) <= 0:
            raise LookupError("unavailable character")
        if char not in self.last:
            self.total, self.last[char] = self.tx.inventory_capacity(self.user, char)
            self.grace[char] = self.tx.grace_capability(char)
        previous = self.last[char]
        serial = allocate_serials(self.total, previous if previous is not None else -1, 1, MAX_INVENTORY)[0]
        if self.initial is None:
            self.initial = character_definitions.values(self.tx.grant_definitions())
        unit = character_definitions.new_instance(self.catalog, char, serial, self.initial)
        if level is not None:
            if self.progression is None:
                self.progression = numeric_rules.load_character_progression(self.tx.grant_definitions())
            unit["exp"] = numeric_rules.character_cumulative_experience_for_level(
                level, self.progression, unit["param"]["em_maxlv"])
            unit["lv"] = level
        unit["is_first"] = previous is None
        self.tx.add_character(self.user, char, serial, character_inventory.encode_character(unit))
        self.total += 1
        self.last[char] = serial
        return character_inventory.project_grace_capability(unit, self.grace[char])


def grant_unit(transaction, user, catalog, char, *, level=None):
    return GrantBatch(transaction, user, catalog).grant(char, level=level)


def apply_stock_settings(transaction, user, unit, catalog):
    """项目约定。按序号选择首个可觉醒的据点同款，自动觉醒免手续费，无目标则保留新卡。"""
    char, serial = unit["char_id"], unit["serial_no"]
    sell, awaken = transaction.character_settings(user, char)
    if not sell and (not awaken or char in grace.FOX_IDS):
        return
    db = transaction.definition_connection()
    inv = database.character.CharacterInventoryTransaction(db)
    if sell:
        price, bonus = stock_actions._sale_price(inv, user, (char, serial), unit)
        wallet.change(inv, user, money=price, anitama=bonus)
    else:
        rules = character_synthesis.load_rules(db)
        for target in transaction.awakening_targets(user, char, serial):
            if (not synthesis.same_form(target, unit)
                    or target["awake_param"]["lv"] >= rules["awakening_max_level"]):
                continue
            updated, _ = synthesis.calculate(target, [unit], "awake", rules, None,
                                              capability=transaction.grace_capability(char),
                                              campaign_active=False)
            character_definitions.project_awake_model(updated["awake_param"], catalog[char])
            updated["skill"] = puzzle_rules.active_skills(unit["param"], updated["awake_param"]["lv"])
            inv.synthesis_update_character(user, char, target["serial_no"],
                                            character_inventory.encode_character(updated))
            break
        else:
            return
    inv.synthesis_delete_character(user, char, serial)
    unit["auto_sell_awake_ret"] = True


def _replay_draw(previous, count, catalog):
    if previous[0] != count:
        raise RequestConflict("request id reused")
    if catalog:
        for unit in previous[1]:
            puzzle_rules.project_awakening(unit["param"])
    return previous[1]


def remaining_free_singles(tx, user, kind, cost, now):
    # 每池按 UTC 日记录已用次数，调整上限不重置进度。
    if not cost.daily_free:
        return 0
    if tx.value(user, f"gacha.{kind}.free_day", -1) != now // 86400:
        return cost.daily_free
    used = tx.value(user, f"gacha.{kind}.free_used")
    return max(0, cost.daily_free - used)


def ticket_draws(tx, user, kind, now):
    # 券入口只有 num，表示可用的非订单抽取次数，不向库存写入代用券。
    if stock_blocked(tx, user):
        return 0
    cost = tx.draw_cost(kind)
    free = remaining_free_singles(tx, user, kind, cost, now)
    return min(2**31 - 1, tx.item_count(user, cost.item) + free)


def material_balance(tx, user, cost):
    if cost.item is not None:
        return tx.item_count(user, cost.item)
    return tx.value(user, "friend") if cost.amount else 0


def stock_blocked(tx, user):
    # MyPageGachaTop checks IsStockCharaOverLitleTooMuch (0x731710–0x731728)
    # before opening the draw action. Boss draws have their own entry rules.
    inventory = database.character.CharacterInventoryTransaction(tx.definition_connection())
    return inventory.character_count(user) >= shop_limits.saved_limits(tx, user)["storage"] + 50


def material_panel(tx, user, kind, now):
    """只展示余额足够且当前请求线路支持的单抽或十连。"""
    cost = tx.draw_cost(kind)
    balance = material_balance(tx, user, cost)
    free = remaining_free_singles(tx, user, kind, cost, now) > 0
    if stock_blocked(tx, user):
        count = 0
    elif free:
        count = 1
    elif balance < cost.amount:
        count = 0
    elif kind != "wonder" and balance >= cost.amount * 10:
        count = 10
    else:
        count = 1
    params = dict(num=balance, defCost=cost.amount, nowCost=0 if free else cost.amount, numExec=count)
    if kind in ("friend", "limited_friend"):
        params["lunch"] = free
    return params


def _charge_draw(tx, user, kind, count, now):
    cost = tx.draw_cost(kind)
    required = cost.amount * (count if kind in database.gacha.UNIT_COSTS else 1)
    if not required:
        return
    if count == 1 and cost.daily_free:
        remaining = remaining_free_singles(tx, user, kind, cost, now)
        if remaining:
            tx.put(user, f"gacha.{kind}.free_day", now // 86400)
            tx.put(user, f"gacha.{kind}.free_used", cost.daily_free - remaining + 1)
            return
    balance = material_balance(tx, user, cost)
    if balance < required:
        raise MissingTicket(kind, "insufficient draw materials")
    if cost.item is None:
        tx.put(user, "friend", balance - required)
    elif tx.consume(user, cost.item, required) != cost.item:
        raise MissingTicket(kind, "invalid draw material")


def draw(db, user_id, count, request_id=None, *, catalog=None, random_pool=False,
         mode="friend", target=None, group=1, area=None, level=None):
    """Draw from visible definitions when enabled, retaining starter-only fixture support."""
    validate_draw(user_id, count, request_id)
    if mode == "campaign":
        kind, count = CAMPAIGN[group]
    elif mode in ("friend", "boss") or mode in TICKETS:
        kind = mode
    else:
        raise ValueError("unknown draw")
    if mode != "friend" and request_id is not None:
        prefix = "campaign" if kind == "box" else kind
        request_id = f"{prefix}:{request_id}"

    with database.gacha.gacha_transaction(db) as transaction:
        return _draw(transaction, user_id, count, request_id, catalog, random_pool, mode, target, kind,
                     area=area, level=level)


def draw_stepup(db, user, data, catalog):
    validate_stepup(data, use_item=True)
    request = data.get("local_request_id")
    validate_draw(user, 1, request)
    kind = step_kind(data["gacha_id"])
    with database.gacha.gacha_transaction(db) as transaction:
        key = None if request is None else f"{kind}:{request}"
        return _stepup_result(transaction, user, kind, key, catalog)


def _stepup_result(transaction, user, kind, request, catalog, receipt=None):
    """One transaction covers the character, step counter and key."""
    from game import gifts

    tx = transaction.progress
    if not tx.save_exists(user):
        raise LookupError("missing save")
    before = tx.value(user, kind)
    units = _draw(transaction, user, 1, request, catalog, True, "stepup", None, kind,
                  receipt=receipt)
    slot = "stepup.bonus." + request if request else None
    if tx.value(user, kind) == before:
        # A replay must show the key earned then, even after later steps.
        bonus = tx.snapshot(user, slot)
        if not bonus:
            raise LookupError("missing step-up reward")
    else:
        key = STEP_KEYS[before % len(STEP_KEYS)]
        items = database.gift_store.items(tx.definition_connection())
        reward = dict(kind="item", id=key, amount=1)
        if key not in items or items[key][0] != key or not gifts.fits(tx, user, [reward], items, {}):
            raise LookupError("step-up reward unavailable")
        award = gifts.grant(tx, user, reward, None, items, {}, server_clock.unix_seconds(), None, "")
        # StepUpGacha.getResultItem 0x58A674 requires a list. getItem
        # 0x58613C then indexes element zero. An empty list crashes the UI.
        bonus = dict(type=0, id=key, name=award["use_item_name"], iconId=award["use_item_icon"],
                     num=award["use_item_num"])
        if slot:
            tx.store(user, slot, bonus)
    return dict(gacha_result=response("stepup", units), item_list=[bonus],
                add_money=0, add_anitama=0, elected=True)


def fulfill_order(db, user, product, receipt, catalog, *, step_group=None):
    """Read the order once under the same lock as replay and inventory writes."""
    if product not in ("boss_gacha", "stepup_gacha", "gacha"):
        raise LookupError("unknown draw product")
    with database.gacha.gacha_transaction(db) as transaction:
        if not transaction.progress.save_exists(user):
            raise LookupError("missing save")
        order = transaction.progress.lookup(user, receipt, product)
        if not order:
            raise LookupError("unknown draw receipt")
        if not catalog:
            raise LookupError("unavailable pool")
        sale, count, target = order
        validate_draw(user, count, None)
        if product == "stepup_gacha":
            if sale != target or count != 1 or step_group != target:
                raise LookupError("invalid step-up order")
            return _stepup_result(transaction, user, step_kind(sale), "bill:" + receipt, catalog, receipt)
        if product == "gacha":
            if sale not in BILL_TABS or count != BILL_TABS[sale][1] or target != 1:
                raise LookupError("invalid draw order")
            kind = BILL_TABS[sale][0]
            units = _draw(transaction, user, count, "bill:" + receipt, catalog,
                          True, kind, None, kind, receipt=receipt)
            return response(kind, units)
        if count != 1 or sale <= 0:
            raise LookupError("invalid boss order")
        units = _draw(transaction, user, count, "bill:" + receipt, catalog, True, "boss", target,
                      "boss", sale=sale, receipt=receipt)
        return response("boss", units, target=target)


def _draw(transaction, user_id, count, request_id, catalog, random_pool, mode, target, kind, *,
          sale=None, receipt=None, area=None, level=None):
    if request_id is not None:
        previous = transaction.previous_draw(user_id, request_id)
        if previous is not None:
            if mode == "boss" and sale is None and transaction.progress.value(user_id, request_id) != target:
                raise RequestConflict("Boss target changed")
            return _replay_draw(previous, count, catalog)
    now = server_clock.unix_seconds()
    if kind == "box":
        kind = active_panel_kind(transaction.progress.draw_configs(), now)
    pool, configured, capture = [], None, None
    if mode == "boss":
        # Boss grants can exceed storage. The client checks overflow on
        # battle entry, independently of this panel's configured stock.
        price, _, pool, configured = boss_pool(transaction.progress, catalog, target, now)
        capture = capture_for(transaction.progress, user_id, target, area, level=level, receipt=receipt)
        if capture and receipt is None and level is None:
            raise BossUnavailable("Missing capture level")
        if capture and boss_free(transaction.progress, user_id, target):
            price = 0
        if not random_pool or count != 1 or bool(price) != (sale is not None):
            raise BossUnavailable("Boss payment route mismatch")
        if sale is not None and sale != price:
            raise BossUnavailable("Boss price changed")
    elif not kind or not transaction.progress.draw_config(kind).is_open(now):
        raise LookupError("outside draw period")
    save = transaction.starter_character(user_id)
    if save is None:
        raise LookupError("save not found")
    char_id = save[0]
    if not character_inventory.is_inventory_number(char_id):
        raise ValueError("invalid starter character id")
    if not random_pool:
        if char_id not in transaction.progress.draw_weights(kind):
            raise LookupError("starter outside draw pool")
        source = transaction.first_owned_character(user_id, char_id)
        if source is None:
            raise LookupError("starter character not owned")
        original = character_inventory._project_character(
            source[1], char_id, source[0], catalog, None, None, None, "gacha.starter")
        character_inventory.encode_character(original)
        if original["char_id"] != char_id or original["serial_no"] != source[0]:
            raise ValueError("inconsistent character instance")

    if not random_pool and kind in database.gacha.SHARED_PANEL_KINDS:
        raise LookupError("campaign requires a pool")
    if random_pool and mode != "boss":
        if kind == "box":
            pool, opened = box_pool(transaction.progress, catalog, user_id)
        else:
            pool, configured = configured_pool(transaction.progress, catalog, kind)
    if random_pool and not pool:
        raise LookupError("empty character pool")
    progress = transaction.progress
    if mode != "boss" and stock_blocked(progress, user_id):
        raise LookupError("character stock over limit")
    if mode != "boss" and receipt is None:
        _charge_draw(progress, user_id, kind, count, now)
    if mode == "stepup":
        if not pool or count != 1:
            raise LookupError("draw unavailable")
        if progress.add(user_id, kind, 1) % len(STEP_KEYS) == 0:
            pool = guaranteed_pool(catalog, kind, pool)
    if kind == "box":
        box = pool if opened else random.sample(pool, min(10, len(pool)))
        if count > len(box):
            raise LookupError("insufficient box contents")
        picks = [box.pop() for _ in range(count)]
        progress.store(user_id, kind, box)
    elif configured is not None:
        # mypage_msg.txt 274, 307 and 315. The receipt records the requested
        # size, while the result includes the additional roll on both ten-pulls.
        size = 3 if kind == "sengoku" else count
        picks = random.choices(pool, weights=[configured[key] for key in pool], k=size)
        if kind in ("rare_10", "sengoku10"):
            bonus_pool = pool
            if kind == "rare_10" and not any(catalog[key]["star_level"] == 5 for key in picks):
                bonus_pool = guaranteed_pool(catalog, kind, pool)
            picks.extend(random.choices(bonus_pool, weights=[configured[key] for key in bonus_pool], k=1))
    else:
        picks = random.choices(pool, k=count) if pool else [char_id] * count

    results = []
    for char_id in picks:
        if catalog:
            captured_level = capture["level"] if capture and target == char_id else None
            unit = grant_unit(transaction, user_id, catalog, char_id, level=captured_level)
            # MyPageCommonDarumaResult.Obj.SetChara consumes this flag for each new card.
            if mode != "boss":
                apply_stock_settings(transaction, user_id, unit, catalog)
            results.append(unit)
            continue
        total, last_serial = transaction.inventory_capacity(user_id, char_id)
        serial_no = allocate_serials(total, last_serial if last_serial is not None else -1,
                                     1, MAX_INVENTORY)[0]
        character = {
            "char_id": char_id, "serial_no": serial_no, "lv": 1, "exp": 0,
            "param": original["param"], "awake_param": {}, "grace": [], "skill": [],
            "new_flag": True,
        }
        data = character_inventory.encode_character(character)
        transaction.add_character(user_id, char_id, serial_no, data)
        results.append(data)
    if mode == "boss" and sale is None and request_id:
        transaction.progress.put(user_id, request_id, target)
    if capture:
        # MyPageBossGet asks for the same offer again on a miss. Only
        # the first direct draw is free. A paid retry needs its own receipt.
        if target in picks:
            transaction.progress.store(user_id, "battle.capture", None)
        elif receipt is not None:
            capture.pop("order", None)
            transaction.progress.store(user_id, "battle.capture", capture)
        transaction.progress.put(user_id, f"boss.draw.{target}", 1)
    transaction.record_draw(user_id, request_id, count,
                            [character_inventory.encode_character(unit) for unit in results])
    return results


def response(mode, units, *, target=None):
    if mode == "boss":
        return dict(get_chara=units[0], first_flag=units[0]["is_first"], boss_get=units[0]["char_id"] == target)
    # v63000 GachaBase.getResultChara indexes every non-null daruma_type
    # alongside chara_array. Null selects the default type for every draw.
    result = {"chara_array": units, "first_flag": [int(unit["is_first"]) for unit in units],
              "getItemParam": None, "getItemNum": 0, "daruma_type": None, "contents_array": []}
    return result
