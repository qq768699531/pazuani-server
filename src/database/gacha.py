from contextlib import contextmanager
from typing import NamedTuple

from sqlalchemy import case, func, literal, select, update
from sqlalchemy.dialects.mysql import insert

from . import structured_values, tables
from .activities import Activities
from .card_queries import stored
from .core import _require_save, _write_transaction, connect
from .inventory import _add_character, _grace_capability, _starter_character, _read_character, normalize_character_uid
from .player import BLACK_SCROLL
from .tables import (
    CharacterInstances as Card, DrawMembers, DrawPoolConfig as PoolConfig, DrawRosters as Roster,
    DrawSerials, GachaConfig,
)

# 固定客户端入口与三期初始特赏。后续特赏编号不复用。
EXTRA_TABS = {
    "gold": "金", "silver": "银", "black": "黑", "wonder": "不可思議ガチャ",
    "rare": "稀有", "rare_10": "稀有十连", "absolute": "必得",
    "sengoku": "战国", "sengoku10": "战国十连", "limited_friend": "限定好友",
    "stepup2": "阶梯二", "stepup3": "阶梯三",
}
MEDAL_POOLS = {"medal": "幻玉", "tough_medal": "強敵幻玉"}
SHARED_PANEL_KINDS = ("box", *MEDAL_POOLS)
POOL_KINDS = ("friend", *SHARED_PANEL_KINDS, "stepup", "boss", "paid", *EXTRA_TABS)


class DrawCost(NamedTuple):
    material: str
    amount: int = 1
    item: int | None = None
    order: bool = False
    daily_free: int | None = None

    def summary(self):
        if self.material == "未配置":
            return self.material
        if not self.amount:
            return "订单" if self.order else "零消耗"
        return f"{self.material} ×{self.amount}" + (" / 订单" if self.order else "")


# 黑卷使用教程发放的 TICKET_9。[指南截图](../../docs/GUIDE_030.md) 只支持单次用量，材料 ID 按项目映射。
UNIT_COSTS = {
    "friend": DrawCost("友情点", 100), "limited_friend": DrawCost("友情点", 100),
    "gold": DrawCost("金卷", 1, 14), "silver": DrawCost("银卷", 1, 15),
    "black": DrawCost("黑卷", 1, BLACK_SCROLL), "wonder": DrawCost("神符", 100, 17),
    "medal": DrawCost("幻玉", 100, 18), "tough_medal": DrawCost("强敌幻玉", 100, 19),
}
# 按请求扣费。十连使用一张大券，特赏共用召集令状。订单标识仅用于配置。
REQUEST_COSTS = {
    "rare": DrawCost("小召集令状", item=3, order=True),
    "rare_10": DrawCost("大召集令状", item=4, order=True),
    "sengoku": DrawCost("小战国绘卷", item=24, order=True),
    "sengoku10": DrawCost("大战国绘卷", item=29, order=True),
    "stepup": DrawCost("特赏代用召唤券", item=3, order=True),
    "box": DrawCost("", 0), "paid": DrawCost("", 0, order=True),
    "absolute": DrawCost("", 0, order=True),
}


def supports_free_singles(kind):
    return kind in UNIT_COSTS or kind in ("rare", "sengoku") or is_step(kind)


def boss_offer(connection):
    return connection.fetch(tables.BossOffer, tables.BossOffer.price, tables.BossOffer.stock, id=1).fetchone() or (None, None)


def set_boss_offer(connection, price, stock):
    connection.remove(tables.BossOffer, id=1)
    connection.add(tables.BossOffer(1, price, stock))


def boss_cost(price, stock):
    if price is None or stock is None:
        return DrawCost("未配置", 0)
    return DrawCost("平台币", price, order=price > 0)


def draw_cost(connection, kind):
    if kind == "boss":
        return boss_cost(*boss_offer(connection))
    cost = UNIT_COSTS.get(kind) or REQUEST_COSTS["stepup" if is_step(kind) else kind]
    if not supports_free_singles(kind):
        return cost
    row = connection.fetch(tables.DailyDrawLimits, tables.DailyDrawLimits.free_singles, kind=kind).fetchone()
    return cost._replace(daily_free=row[0] if row else int(kind == "friend"))


def set_daily_free(connection, kind, count):
    if not supports_free_singles(kind) or type(count) is not int or not 0 <= count < 2**31:
        raise ValueError("无效的每日免费单抽次数")
    connection.sync(tables.DailyDrawLimits(kind, count))


def _friend_config():
    config = GachaConfig
    defaults = select(
        literal("friend"), literal(0),
        case((config.title == "ローカル無料テスト", "無料テスト"), else_=config.title),
        case((config.description == "所持済み初期キャラのコピー", "対象の武将から抽選"), else_=config.description),
    ).where(config.id == 1)
    return insert(PoolConfig.__table__).prefix_with("IGNORE").from_select(
        ["kind", "enabled", "title", "description"], defaults)


def _close_empty():
    kind = case((PoolConfig.kind == "rare_10", "rare"), else_=PoolConfig.kind)
    members = select(DrawMembers.kind).where(DrawMembers.kind == kind).exists()
    return update(PoolConfig).where(PoolConfig.enabled == 1, ~members).values(enabled=0)


def _advance(key, expected):
    return update(Roster).where(Roster.kind == key, Roster.revision == expected).values(revision=Roster.revision + 1)


def _capacity(user, character):
    last = (select(DrawSerials.last_serial)
            .where(DrawSerials.user_id == user, DrawSerials.char_id == character).scalar_subquery())
    latest = func.max(case((Card.char_id == character, Card.serial_no)))
    return select(func.count(), latest, last).select_from(Card).where(Card.user_id == user)


def initialize_gacha(path):
    """Return True only on the first creation of the fixed draw pools."""
    with _write_transaction(path) as connection:
        # 新活动池各自登记一次。清空、编辑或删除后均保留版本，不覆盖后台操作。
        for kind, label in MEDAL_POOLS.items():
            if connection.add(tables.DrawRosters(kind, 0), ignore=True).rowcount:
                connection.add(tables.DrawPoolConfig(None, kind, label + "ガチャ", "強化・覚醒用武将", None, None),
                               ignore=True)
        # 即使所有池都已删除，仍保留版本和特赏编号，重启不重建。
        if connection.fetch(tables.DrawRosters, tables.DrawRosters.revision, kind='friend').fetchone():
            connection.execute(_close_empty())
            return False
        connection.add_all((tables.DrawRosters(roster_kind(k), 0) for k in POOL_KINDS), ignore=True)
        connection.execute(_friend_config())
        configs = [
            *((kind, title, "対象の武将から抽選") for kind, title in EXTRA_TABS.items()),
            ("box", "BOXガチャ", "重複なし"),
            ("stepup", "ステップアップガチャ", "召集令状１枚で１回、３回目は最高レア"),
            ("boss", "指定首领", "指定目标召唤"),
            ("paid", "普通订单", "单抽或十连"),
        ]
        connection.add_all((tables.DrawPoolConfig(None, *config, None, None) for config in configs), ignore=True)
        connection.execute(_close_empty())
        return True


class DrawConfig(NamedTuple):
    title: str
    description: str
    starts_at: int | None
    ends_at: int | None
    enabled: int

    def enabled_at(self, now):
        return bool(self.enabled) and (self.ends_at is None or now < self.ends_at)

    def is_open(self, now):
        return self.enabled_at(now) and (self.starts_at is None or self.starts_at <= now)


def _settings(row):
    return DrawConfig(row.title, row.description, row.starts_at, row.ends_at, row.enabled)


def config(connection, kind):
    row = connection.get(tables.DrawPoolConfig, kind=kind)
    if not row:
        raise LookupError("draw configuration unavailable")
    return _settings(row)


def close_shared_pools(connection, kinds):
    connection.change_many(tables.DrawPoolConfig, (tables.DrawPoolConfig.enabled,), [(0, kind) for kind in kinds])


def boss_configuration(connection):
    # Keep the same acquisition order for readers and editors.
    settings = config(connection, "boss")
    weights = dict(connection.fetch(
                       tables.DrawMembers, tables.DrawMembers.char_id, tables.DrawMembers.weight,
                       order_by=(tables.DrawMembers.sequence_no,), kind='boss'))
    return settings, weights, boss_offer(connection)


@contextmanager
def boss_panel_configuration(path, user):
    with connect(path) as connection:
        if not Activities(connection).save_exists(user):
            raise LookupError("missing save")
        yield Activities(connection), boss_configuration(connection)


def read_configs(connection):
    return {row.kind: _settings(row) for row in connection.find(
        tables.DrawPoolConfig, order_by=(tables.DrawPoolConfig.sequence_no,))}


def configs(path):
    with connect(path) as connection, connection:
        return read_configs(connection)


class GachaTransaction:
    def __init__(self, connection):
        self._connection = connection
        self.progress = Activities(connection)

    def grant_definitions(self):
        return self._connection.reader(shared=True)

    def grace_capability(self, character_id):
        return _grace_capability(self.grant_definitions(), character_id)

    def definition_connection(self):
        return self._connection

    def previous_draw(self, user_id, request_id):
        # Serialize retries on the existing player row before looking for a new receipt.
        _require_save(self._connection, user_id)
        row = self._connection.fetch(
                  tables.GachaDraws, tables.GachaDraws.count, tables.GachaDraws.id, user_id=user_id,
                  request_id=request_id).fetchone()
        if row is None:
            return None
        result = structured_values.unflatten(
            self._connection.fetch(
                tables.GachaResultNodes, tables.GachaResultNodes.node, tables.GachaResultNodes.parent,
                tables.GachaResultNodes.field, tables.GachaResultNodes.kind, tables.GachaResultNodes.value,
                order_by=(tables.GachaResultNodes.node,), draw_id=row[1]).fetchall())
        for unit in result:
            if "uid" in unit or "costume_change_id" in unit:
                normalize_character_uid(unit)
        return row[0], result

    def starter_character(self, user_id):
        return _starter_character(self._connection, user_id)

    def character_settings(self, user_id, character_id):
        return self._connection.fetch(
                   tables.CharacterSettings, tables.CharacterSettings.auto_sell,
                   tables.CharacterSettings.auto_awake, user_id=user_id, char_id=character_id).fetchone() or (False, False)

    def awakening_targets(self, user_id, character_id, serial):
        for (sn,) in self._connection.execute(select(Card.serial_no).where(
                Card.user_id == user_id, Card.char_id == character_id, Card.serial_no < serial,
                ~stored(Card)).order_by(Card.serial_no)):
            yield _read_character(self._connection, user_id, character_id, sn)

    def first_owned_character(self, user_id, character_id):
        row = self._connection.execute(select(Card.serial_no).where(
            Card.user_id == user_id, Card.char_id == character_id).order_by(Card.serial_no).limit(1)).fetchone()
        return None if row is None else (row[0], _read_character(self._connection, user_id, character_id, row[0]))

    def inventory_capacity(self, user_id, character_id):
        total, owned, previous = self._connection.execute(_capacity(user_id, character_id)).fetchone()
        return total, max((n for n in (owned, previous) if n is not None), default=None)

    def add_character(self, user_id, character_id, serial_no, data):
        _add_character(self._connection, user_id, character_id, serial_no, data)

    def record_draw(self, user_id, request_id, count, result):
        _require_save(self._connection, user_id)
        rows = structured_values.flatten(result)
        cursor = self._connection.add(tables.GachaDraws(None, user_id, request_id, count))
        self._connection.add_all(
            tables.GachaResultNodes(cursor.lastrowid, *row) for row in rows)


@contextmanager
def gacha_transaction(path):
    with _write_transaction(path) as connection:
        yield GachaTransaction(connection)


def roster_kind(kind):
    return "rare" if kind == "rare_10" else kind


def is_step(kind):
    return kind == "stepup" or (kind.startswith("stepup") and kind[6:].isdecimal())


def step_number(kind):
    return 1 if kind == "stepup" else int(kind[6:])


def create_pool(path, title, kind="stepup"):
    if not isinstance(title, str) or not title.strip() or not title.isprintable() or len(title) > 100:
        raise ValueError("请填写有效卡池名称")
    with _write_transaction(path) as connection:
        if kind == "stepup":
            numbers = [step_number(row[0]) for row in connection.execute(select(Roster.kind).where(Roster.kind.startswith("stepup")))]
            group = max(numbers, default=0) + 1
            if group >= 2**31:
                raise ValueError("特赏编号已用尽")
            kind = f"stepup{group}"
        elif kind not in POOL_KINDS or is_step(kind) or kind in read_configs(connection):
            raise ValueError("卡池入口无效或已存在")
        connection.add(tables.DrawRosters(roster_kind(kind), 0), ignore=True)
        connection.add(tables.DrawPoolConfig(None, kind, title.strip(), "対象の武将から抽選", None, None), ignore=True)
        return {"kind": kind, "title": title.strip()}


def delete_pool(path, kind):
    with _write_transaction(path) as connection:
        return delete_locked(connection, kind)


def delete_locked(connection, kind):
    if not isinstance(kind, str) or not connection.remove(tables.DrawPoolConfig, kind=kind).rowcount:
        raise ValueError("卡池不存在")
    if kind == "boss":
        connection.remove(tables.BossOffer, id=1)
    connection.remove(tables.DailyDrawLimits, kind=kind)
    key = roster_kind(kind)
    if not any(roster_kind(other) == key for other in read_configs(connection)):
        revision = connection.fetch(tables.DrawRosters, tables.DrawRosters.revision, kind=key).fetchone()[0]
        connection.execute(_advance(key, revision))
        connection.remove(tables.DrawMembers, kind=key)
    return {"deleted": kind}


def read_roster(connection, kind):
    if not isinstance(kind, str) or not connection.exists(tables.DrawPoolConfig, kind=kind):
        raise ValueError("卡池不存在")
    key = roster_kind(kind)
    revision = connection.get(tables.DrawRosters, kind=key).revision
    entries = [{"id": row.char_id, "weight": row.weight}
               for row in connection.find(tables.DrawMembers, order_by=(tables.DrawMembers.sequence_no,), kind=key)]
    return {"revision": revision, "entries": entries}


def pools_for(path, kind):
    with connect(path) as connection, connection:
        return read_roster(connection, kind)


def replace_entries(connection, kind, rows, expected):
    key = roster_kind(kind)
    if connection.execute(_advance(key, expected)).rowcount != 1:
        raise ValueError("卡池已被修改，请重新读取后再编辑")
    connection.remove(tables.DrawMembers, kind=key)
    connection.add_all(tables.DrawMembers(None, key, char, weight) for char, weight in rows)
    connection.execute(_close_empty())


def save_pools(path, kind, entries, expected, eligible):
    with _write_transaction(path) as connection:
        return replace_roster(connection, kind, entries, expected, eligible)


def replace_roster(connection, kind, entries, expected, eligible):
    if type(expected) is not int or not 0 <= expected < 2**53 or not isinstance(entries, list):
        raise ValueError("卡池版本或名单无效")
    rows = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"id", "weight"}:
            raise ValueError("卡池条目无效")
        key, weight = entry["id"], entry["weight"]
        if type(key) is not int or key not in eligible or key in rows:
            raise ValueError("武将不可用或重复，请重新读取并检查名单")
        if type(weight) is not int or not 1 <= weight <= 1000000:
            raise ValueError("权重须为 1 至 1000000 的整数")
        if kind == "box" and weight != 1:
            raise ValueError("该卡池仅支持名单")
        rows[key] = weight
    read_roster(connection, kind)
    replace_entries(connection, kind, rows.items(), expected)
    return read_roster(connection, kind)
