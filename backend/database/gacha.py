from contextlib import contextmanager
from .core import _require_save, _sql, _write_transaction, connect
from .inventory import _add_character, _grace_capability, _starter_character, _read_character, normalize_character_uid
from .paths import DatabasePaths
from . import structured_values
from .activities import Activities

def initialize_gacha(path):
    with _write_transaction(path) as connection:
        connection.execute(
            _sql("initialize_gacha_01")
        )
        connection.execute(_sql("initialize_gacha_result_nodes"))
        connection.execute(_sql("initialize_draw_serials"))
        for statement in ("create_friend_pool_settings", "default_friend_pool_settings", "create_friend_pool_entries"):
            connection.execute(_sql(statement))
        if not isinstance(path, DatabasePaths):
            connection.execute(_sql("initialize_gacha_config"))
            connection.execute(_sql("initialize_gacha_config_default"))

def gacha_config(path):
    with connect(path) as connection:
        return connection.execute(_sql("gacha_config")).fetchone()

class GachaTransaction:
    def __init__(self, connection):
        self._connection = connection
        self.progress = Activities(connection)

    def grace_capability(self, character_id):
        return _grace_capability(self._connection, character_id)

    def definition_connection(self):
        return self._connection

    def config(self):
        return self._connection.execute(_sql("gacha_config")).fetchone()

    def friend_weights(self):
        active, _ = self._connection.execute(_sql("friend_pool_settings")).fetchone()
        if active is None:
            return None
        return dict(self._connection.execute(_sql("active_friend_weights"), (active,)))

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


def _friend_pools(connection):
    active, revision = connection.execute(_sql("friend_pool_settings")).fetchone()
    pools = {}
    for name, char_id, weight in connection.execute(_sql("friend_pool_entries")):
        pools.setdefault(name, []).append({"id": char_id, "weight": weight})
    return {"revision": revision, "active": active,
            "pools": [{"name": name, "entries": entries} for name, entries in pools.items()]}


def friend_pools(path):
    with connect(path) as connection:
        with connection:
            connection.execute(_sql("begin_friend_snapshot"))
            return _friend_pools(connection)


def save_friend_pools(path, active, pools, expected, eligible):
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
        if not isinstance(entries, list) or not entries:
            raise ValueError("每个方案至少需一名武将")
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
            rows.append((name, key, weight))
    if active is not None and (not isinstance(active, str) or active not in names):
        raise ValueError("生效方案不存在")
    with _write_transaction(path) as connection:
        if connection.execute(_sql("replace_friend_settings"), (active, expected)).rowcount != 1:
            raise ValueError("卡池已被修改，请重新读取后再编辑")
        connection.execute(_sql("clear_friend_entries"))
        connection.executemany(_sql("insert_friend_entry"), rows)
        return _friend_pools(connection)
