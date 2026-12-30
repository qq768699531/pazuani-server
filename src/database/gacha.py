from contextlib import contextmanager
from typing import NamedTuple
from .core import _require_save, _sql, _write_transaction, connect, shared_reader
from .inventory import _add_character, _grace_capability, _starter_character, _read_character, normalize_character_uid
from . import structured_values
from .activities import Activities
from .player import BLACK_SCROLL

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
    return connection.execute(_sql("boss_offer")).fetchone() or (None, None)


def set_boss_offer(connection, price, stock):
    connection.execute(_sql("clear_boss_offer"))
    connection.execute(_sql("insert_boss_offer"), (price, stock))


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
    row = connection.execute(_sql("daily_draw_limit"), (kind,)).fetchone()
    return cost._replace(daily_free=row[0] if row else int(kind == "friend"))


def set_daily_free(connection, kind, count):
    if not supports_free_singles(kind) or type(count) is not int or not 0 <= count < 2**31:
        raise ValueError("无效的每日免费单抽次数")
    connection.execute(_sql("set_daily_draw_limit"), (kind, count))


def initialize_gacha(path):
    """Return True only on the first creation of the fixed draw pools."""
    with _write_transaction(path) as connection:
        # 新活动池各自登记一次。清空、编辑或删除后均保留版本，不覆盖后台操作。
        for kind, label in MEDAL_POOLS.items():
            if connection.execute(_sql("new_roster"), (kind,)).rowcount:
                connection.execute(_sql("seed_draw_config"), (kind, label + "ガチャ", "強化・覚醒用武将"))
        # 即使所有池都已删除，仍保留版本和特赏编号，重启不重建。
        if connection.execute(_sql("roster_revision"), ("friend",)).fetchone():
            connection.execute(_sql("close_empty_draw_pools"))
            return False
        connection.executemany(_sql("new_roster"), [(roster_kind(k),) for k in POOL_KINDS])
        connection.execute(_sql("seed_friend_config"))
        connection.executemany(_sql("seed_extra_tab"), EXTRA_TABS.items())
        connection.executemany(_sql("seed_draw_config"), [
            ("box", "BOXガチャ", "重複なし"),
            ("stepup", "ステップアップガチャ", "召集令状１枚で１回、３回目は最高レア"),
            ("boss", "指定首领", "指定目标召唤"),
            ("paid", "普通订单", "单抽或十连"),
        ])
        connection.execute(_sql("close_empty_draw_pools"))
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


def config(connection, kind):
    row = connection.execute(_sql("draw_config"), (kind,)).fetchone()
    if not row:
        raise LookupError("draw configuration unavailable")
    return DrawConfig(*row)


def boss_configuration(connection):
    # Keep the same acquisition order for readers and editors.
    settings = config(connection, "boss")
    weights = dict(connection.execute(_sql("draw_weights"), ("boss",)))
    return settings, weights, boss_offer(connection)


@contextmanager
def boss_panel_configuration(path, user):
    with connect(path) as connection:
        connection.execute(_sql("begin_pool_snapshot"))
        if not Activities(connection).save_exists(user):
            raise LookupError("missing save")
        yield Activities(connection), boss_configuration(connection)


def read_configs(connection):
    return {kind: DrawConfig(*row) for kind, *row in connection.execute(_sql("list_draw_configs"))}


def configs(path):
    with connect(path) as connection, connection:
        connection.execute(_sql("begin_pool_snapshot"))
        return read_configs(connection)


class GachaTransaction:
    def __init__(self, connection):
        self._connection = connection
        self.progress = Activities(connection)

    def grant_definitions(self):
        return shared_reader(self._connection)

    def grace_capability(self, character_id):
        return _grace_capability(self.grant_definitions(), character_id)

    def definition_connection(self):
        return self._connection

    def previous_draw(self, user_id, request_id):
        # Serialize retries on the existing player row before looking for a new receipt.
        _require_save(self._connection, user_id)
        row = self._connection.execute(
            _sql("gachatransaction_previous_draw_01"),
            (user_id, request_id),
        ).fetchone()
        if row is None:
            return None
        result = structured_values.unflatten(
            self._connection.execute(_sql("select_gacha_result_nodes"), (row[1],)).fetchall())
        for unit in result:
            if "uid" in unit or "costume_change_id" in unit:
                normalize_character_uid(unit)
        return row[0], result

    def starter_character(self, user_id):
        return _starter_character(self._connection, user_id)

    def character_settings(self, user_id, character_id):
        return self._connection.execute(_sql("draw_character_settings"),
                                        (user_id, character_id)).fetchone() or (False, False)

    def awakening_targets(self, user_id, character_id, serial):
        for (sn,) in self._connection.execute(_sql("draw_awakening_targets"), (user_id, character_id, serial)):
            yield _read_character(self._connection, user_id, character_id, sn)

    def first_owned_character(self, user_id, character_id):
        row = self._connection.execute(
            _sql("gachatransaction_first_owned_character_01"),
            (user_id, character_id),
        ).fetchone()
        return None if row is None else (row[0], _read_character(self._connection, user_id, character_id, row[0]))

    def inventory_capacity(self, user_id, character_id):
        total, owned, previous = self._connection.execute(
            _sql("gachatransaction_inventory_capacity_01"), (character_id, user_id)
        ).fetchone()
        return total, max((n for n in (owned, previous) if n is not None), default=None)

    def add_character(self, user_id, character_id, serial_no, data):
        _add_character(self._connection, user_id, character_id, serial_no, data)

    def record_draw(self, user_id, request_id, count, result):
        _require_save(self._connection, user_id)
        rows = structured_values.flatten(result)
        cursor = self._connection.execute(
            _sql("gachatransaction_record_draw_01"),
            (user_id, request_id, count),
        )
        self._connection.executemany(
            _sql("insert_gacha_result_node"), ((cursor.lastrowid, *row) for row in rows))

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
            numbers = [step_number(row[0]) for row in connection.execute(_sql("stepup_numbers"))]
            group = max(numbers, default=0) + 1
            if group >= 2**31:
                raise ValueError("特赏编号已用尽")
            kind = f"stepup{group}"
        elif kind not in POOL_KINDS or is_step(kind) or kind in read_configs(connection):
            raise ValueError("卡池入口无效或已存在")
        connection.execute(_sql("new_roster"), (roster_kind(kind),))
        connection.execute(_sql("seed_extra_tab"), (kind, title.strip()))
        return {"kind": kind, "title": title.strip()}


def delete_pool(path, kind):
    with _write_transaction(path) as connection:
        return delete_locked(connection, kind)


def delete_locked(connection, kind):
    if not isinstance(kind, str) or not connection.execute(_sql("delete_draw_config"), (kind,)).rowcount:
        raise ValueError("卡池不存在")
    if kind == "boss":
        connection.execute(_sql("clear_boss_offer"))
    connection.execute(_sql("clear_daily_draw_limit"), (kind,))
    key = roster_kind(kind)
    if not any(roster_kind(other) == key for other in read_configs(connection)):
        revision = connection.execute(_sql("roster_revision"), (key,)).fetchone()[0]
        connection.execute(_sql("replace_draw_settings"), (key, revision))
        connection.execute(_sql("clear_draw_entries"), (key,))
    return {"deleted": kind}


def read_roster(connection, kind):
    if not isinstance(kind, str) or not connection.execute(_sql("draw_config"), (kind,)).fetchone():
        raise ValueError("卡池不存在")
    key = roster_kind(kind)
    revision = connection.execute(_sql("roster_revision"), (key,)).fetchone()[0]
    entries = [{"id": char, "weight": weight}
               for char, weight in connection.execute(_sql("draw_weights"), (key,))]
    return {"revision": revision, "entries": entries}


def pools_for(path, kind):
    with connect(path) as connection, connection:
        connection.execute(_sql("begin_pool_snapshot"))
        return read_roster(connection, kind)


def _replace(connection, kind, rows, expected):
    key = roster_kind(kind)
    if connection.execute(_sql("replace_draw_settings"), (key, expected)).rowcount != 1:
        raise ValueError("卡池已被修改，请重新读取后再编辑")
    connection.execute(_sql("clear_draw_entries"), (key,))
    connection.executemany(_sql("insert_draw_entry"), ((key, char, weight) for char, weight in rows))
    connection.execute(_sql("close_empty_draw_pools"))


def seed_rosters(path, rosters, *, open_tabs=None):
    with _write_transaction(path) as connection:
        configs = read_configs(connection)
        available = {roster_kind(kind) for kind in configs}
        published = {roster_kind(kind) for kind, settings in configs.items() if settings.enabled}
        for kind, roster in rosters.items():
            if kind not in available or kind in published:
                continue
            if connection.execute(_sql("roster_revision"), (kind,)).fetchone()[0] != 0:
                continue
            if connection.execute(_sql("draw_weights"), (kind,)).fetchone():
                continue
            if kind == "boss" and boss_offer(connection) != (None, None):
                continue
            _replace(connection, kind, ((char, 1) for char in roster), 0)
            if open_tabs:
                # Use the same database validation and publication checks as
                # the editor, atomically with first-install roster creation.
                from . import admin_player
                for tab, (title, description) in open_tabs.items():
                    if tab not in configs or roster_kind(tab) != kind:
                        continue
                    settings = configs[tab]
                    if settings.starts_at is not None or settings.ends_at is not None:
                        continue
                    changes = dict(title=title, description=description, enabled=True)
                    if tab == "boss":
                        changes.update(price=120, stock=0)
                    current = admin_player._gacha_config(connection, tab)
                    admin_player._update_config(connection, changes, current["revision"], tab, None)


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
    _replace(connection, kind, rows.items(), expected)
    return read_roster(connection, kind)
