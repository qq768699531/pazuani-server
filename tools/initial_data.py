"""仅在建库时写入道具和卡池，名单沿用后台的发布校验。"""

from database import definitions, tables
from database.gacha import (
    EXTRA_TABS, MEDAL_POOLS, POOL_KINDS, boss_offer, read_configs, replace_entries, roster_kind,
)
from database.player import BIG_BOSS_TICKET, BIG_BOSS_TICKET_ICON, BLACK_SCROLL
from game import character_definitions, draw_settings, gacha


# [道具来源](../docs/SOURCES.md#赠礼与抽取) 仅支持名称和用途。库存 ID 与图标编号分开。
ITEM_DEFINITIONS = (
    (0, "士気回復薬", 45, "士気を最大まで回復させます。"),
    (1, "不屈の薬", 46, "「不屈の薬」を使用し、バトルを続けます。"),
    (2, "拠点拡張", 47, "拠点を５マス拡張します。"),
    (3, "召集令状", 48, "１枚でレアガチャを１回無料で回せます。"),
    (4, "大召集令状", 49, "１枚で１０連レアガチャを１回無料で回せます。"),
    (5, "説得アイテム（小）", 50, "総大将を説得し仲間にします。"),
    (6, "説得アイテム（中）", 51, "総大将を説得し仲間にします。"),
    (7, "説得アイテム（大）", 52, "総大将を説得し仲間にします。"),
    (BIG_BOSS_TICKET, "妖魔符", BIG_BOSS_TICKET_ICON, "妖魔を召喚します。"),
    (11, "闘志回復薬（小）", 55, "闘志を１回復します。"),
    (12, "闘志回復薬（大）", 56, "闘志を最大まで回復させます。"),
    (14, "金の巻物", 57, "金ガチャをまわすことができます。"),
    (15, "銀の巻物", 58, "銀ガチャをまわすことができます。"),
    (17, "不可思議な神符", 140, "１００枚でガチャを１回まわせます。"),
    (18, "幻玉", 195, "幻ガチャで使用します。"),
    (19, "強敵幻玉", 196, "強敵戦の幻ガチャで使用します。"),
    (BLACK_SCROLL, "黒の巻物", 65, "「名前付き武将確定」の黒ガチャをまわすことができます。"),
    (24, "戦国絵巻", 147, "３連の戦国ガチャを回せるガチャ券です。"),
    (25, "銅ダルマの鍵", 180, "銅の扉を開けることができます。"),
    (26, "銀ダルマの鍵", 181, "銀の錠前を開けることができます。"),
    (27, "金ダルマの鍵", 182, "金の錠前を開けることができます。"),
    (29, "大戦国絵巻", 189, "１０連戦国ガチャを回せるガチャ券です。"),
    (37, "進化アイテム所持数拡張", 47, "進化アイテム所持数を１拡張します。"),
)


# 卡池名单按时期和形态核对。混合不同期别及等权是项目约定，不能由画师发帖推出原服权重。
# [资料来源](../docs/SOURCES.md#赠礼与抽取)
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
CAMPAIGN_BOSSES = dict.fromkeys(gacha.CAMPAIGN_BOSSES, 5)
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


def prepare(connection):
    connection.add(tables.CharaBoostRevision(1, 0), ignore=True)
    connection.add(tables.GiftRevision(1, 0), ignore=True)
    # 用户暂定 use_item_id、ctgry_id 均取库存 ID。不得覆盖已编辑的定义。
    connection.add_all((tables.ItemMaster(key, key, name, description, key, icon)
                        for key, name, icon, description in ITEM_DEFINITIONS), ignore=True)
    connection.add_all((tables.DrawRosters(roster_kind(k), 0) for k in POOL_KINDS), ignore=True)
    friend = connection.get(tables.GachaConfig, id=1)
    if friend is None:
        raise ValueError("missing friend draw configuration")
    configs = [
        *((kind, label + "ガチャ", "強化・覚醒用武将") for kind, label in MEDAL_POOLS.items()),
        ("friend", friend.title, friend.description),
        *((kind, title, "対象の武将から抽選") for kind, title in EXTRA_TABS.items()),
        ("box", "BOXガチャ", "重複なし"),
        ("stepup", "ステップアップガチャ", "召集令状１枚で１回、３回目は最高レア"),
        ("boss", "指定首领", "指定目标召唤"),
        ("paid", "普通订单", "单抽或十连"),
    ]
    connection.add_all((tables.DrawPoolConfig(None, *config, None, None) for config in configs), ignore=True)


def initialize(pool):
    # 删除卡池仍保留其版本。重复执行不能重建已删除的池或覆盖后台编辑。
    with pool.connection() as db, db:
        db.begin(write=True)
        if db.exists(tables.DrawRosters, kind="friend"):
            return
        records, indexes = definitions.read_connection(db)
        catalog = character_definitions.parse(*records, indexes=indexes)
        prepare(db)
        seed_guide_pools(db, catalog, startup=True)


def seed_guide_pools(db, catalog, *, startup=False):
    """首次建库发布已核对的常驻名单。单独导入候选不改变开关。"""
    available = set(gacha.pool_ids(catalog))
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
        _seed_rosters(db, complete, open_tabs=_INITIAL_TABS if startup else None)


def _seed_rosters(connection, rosters, *, open_tabs):
    configs = read_configs(connection)
    available = {roster_kind(kind) for kind in configs}
    published = {roster_kind(kind) for kind, settings in configs.items() if settings.enabled}
    for kind, roster in rosters.items():
        if kind not in available or kind in published:
            continue
        if connection.fetch(tables.DrawRosters, tables.DrawRosters.revision, kind=kind).fetchone()[0] != 0:
            continue
        if connection.fetch(
               tables.DrawMembers, tables.DrawMembers.char_id, tables.DrawMembers.weight,
               order_by=(tables.DrawMembers.sequence_no,), kind=kind).fetchone():
            continue
        if kind == "boss" and boss_offer(connection) != (None, None):
            continue
        replace_entries(connection, kind, ((char, 1) for char in roster), 0)
        if open_tabs:
            for tab, (title, description) in open_tabs.items():
                if tab not in configs or roster_kind(tab) != kind:
                    continue
                settings = configs[tab]
                if settings.starts_at is not None or settings.ends_at is not None:
                    continue
                changes = dict(title=title, description=description, enabled=True)
                if tab == "boss":
                    changes.update(price=120, stock=0)
                current = draw_settings.read(connection, tab)
                draw_settings.update(connection, changes, current["revision"], tab, None)
