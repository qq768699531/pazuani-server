from contextlib import contextmanager
from typing import NamedTuple
from .core import _require_save, _sql, _write_transaction, connect
from .inventory import _add_character, _grace_capability, _starter_character, _read_character, normalize_character_uid
from .paths import DatabasePaths
from . import structured_values
from .activities import Activities

STEP_KINDS = ("stepup", "stepup2", "stepup3")
# 每个页签独立配置，初始不选用方案。
EXTRA_TABS = {
    "gold": "金", "silver": "银", "black": "黑", "wonder": "奇迹",
    "rare": "稀有", "rare_10": "稀有十连", "absolute": "必得",
    "sengoku": "战国", "sengoku10": "战国十连", "limited_friend": "限定好友",
    "stepup2": "阶梯二", "stepup3": "阶梯三",
}
POOL_KINDS = ("friend", "box", "stepup", "boss", "paid", *EXTRA_TABS)


def initialize_gacha(path):
    with _write_transaction(path) as connection:
        connection.execute(
            _sql("initialize_gacha_01")
        )
        connection.execute(_sql("initialize_gacha_result_nodes"))
        connection.execute(_sql("initialize_draw_serials"))
        # 旧好友表只导入一次，保留方案顺序、启用选择和版本。
        for statement in ("create_friend_pool_settings", "default_friend_pool_settings", "create_friend_pool_entries",
                          "create_draw_pool_settings", "create_draw_pool_entries",
                          "import_friend_entries", "import_friend_settings",
                          "create_draw_plans", "import_draw_plans"):
            connection.execute(_sql(statement))
        connection.executemany(_sql("default_draw_pool_settings"), [(kind,) for kind in POOL_KINDS])
        if not isinstance(path, DatabasePaths):
            connection.execute(_sql("initialize_gacha_config"))
            connection.execute(_sql("initialize_gacha_config_default"))

        # 测试兼容迁移。仅继承旧好友文案，后续每种抽取独立维护。
        connection.execute(_sql("create_draw_config"))
        if "enabled" not in {row[1] for row in connection.execute(_sql("draw_config_columns"))}:
            connection.execute(_sql("add_draw_switch"))
        connection.execute(_sql("seed_friend_config"))
        connection.executemany(_sql("seed_extra_tab"), EXTRA_TABS.items())
        connection.executemany(_sql("seed_draw_config"), [
            ("box", "演習箱", "重複なし"),
            ("stepup", "演習召喚", "レア召喚券1枚または模擬決済・3回目は最高レア"),
            ("boss", "指定首领", "指定目标召唤"),
            ("paid", "普通订单", "单抽或十连"),
        ])
        connection.execute(_sql("close_empty_draw_pools"))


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


def configs(path):
    with connect(path) as connection, connection:
        connection.execute(_sql("begin_pool_snapshot"))
        return {kind: config(connection, kind) for kind in POOL_KINDS}


class GachaTransaction:
    def __init__(self, connection):
        self._connection = connection
        self.progress = Activities(connection)

    def grace_capability(self, character_id):
        return _grace_capability(self._connection, character_id)

    def definition_connection(self):
        return self._connection

    def previous_draw(self, user_id, request_id):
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


def _read_pools(connection, kind):
    active, revision = connection.execute(_sql("draw_pool_settings"), (kind,)).fetchone()
    pools = {}
    for name, char_id, weight in connection.execute(_sql("draw_pool_entries"), (kind,)):
        entries = pools.setdefault(name, [])
        if char_id is not None:
            entries.append({"id": char_id, "weight": weight})
    return {"revision": revision, "active": active,
            "pools": [{"name": name, "entries": entries} for name, entries in pools.items()]}


def pools_for(path, kind):
    if kind not in POOL_KINDS:
        raise ValueError("未知卡池类型")
    with connect(path) as connection:
        with connection:
            connection.execute(_sql("begin_pool_snapshot"))
            return _read_pools(connection, kind)


def friend_pools(path):
    return pools_for(path, "friend")


def save_friend_pools(path, active, pools, expected, eligible):
    return save_pools(path, "friend", active, pools, expected, eligible)


def save_pools(path, kind, active, pools, expected, eligible, *, existing_only=False):
    if kind not in POOL_KINDS:
        raise ValueError("未知卡池类型")
    if (type(expected) is not int or not 0 <= expected < 2**53
            or not isinstance(pools, list) or len(pools) > 32):
        raise ValueError("卡池版本无效或方案超过 32 个")
    names, rows = set(), []
    for pool in pools:
        if not isinstance(pool, dict) or set(pool) != {"name", "entries"}:
            raise ValueError("卡池格式无效")
        name, entries = pool["name"], pool["entries"]
        if (not isinstance(name, str) or not 1 <= len(name) <= 50 or name != name.strip()
                or not name.isprintable() or name in names):
            raise ValueError("卡池名称无效或重复")
        names.add(name)
        if not isinstance(entries, list):
            raise ValueError("卡池成员格式无效")
        if kind in STEP_KINDS and len(entries) > 5:
            raise ValueError("阶梯召唤最多展示 5 名武将")
        seen = set()
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {"id", "weight"}:
                raise ValueError("卡池条目无效")
            key, weight = entry["id"], entry["weight"]
            if type(key) is not int or key not in eligible or key in seen:
                raise ValueError("武将不可用或重复，请重新读取并检查名单")
            if type(weight) is not int or not 1 <= weight <= 1000000:
                raise ValueError("权重须为 1 至 1000000 的整数")
            seen.add(key)
            if kind in ("box", "boss") and weight != 1:
                raise ValueError("该卡池仅支持名单")
            rows.append((kind, name, key, weight))
    if active is not None and (not isinstance(active, str) or active not in names):
        raise ValueError("生效方案不存在")
    with _write_transaction(path) as connection:
        if connection.execute(_sql("replace_draw_settings"), (active, kind, expected)).rowcount != 1:
            raise ValueError("卡池已被修改，请重新读取后再编辑")
        if existing_only:
            # The editor submits plans in their original order, including when renaming them.
            def members(plans):
                return [{entry["id"] for entry in plan["entries"]} for plan in plans]

            if members(pools) != members(_read_pools(connection, kind)["pools"]):
                raise ValueError("后台不能增删卡池方案或成员")
        connection.execute(_sql("clear_draw_plans"), (kind,))
        connection.executemany(_sql("insert_draw_plan"), [(kind, p["name"]) for p in pools])
        connection.execute(_sql("clear_draw_entries"), (kind,))
        connection.executemany(_sql("insert_draw_entry"), rows)
        connection.execute(_sql("close_empty_draw_pools"))
        return _read_pools(connection, kind)
