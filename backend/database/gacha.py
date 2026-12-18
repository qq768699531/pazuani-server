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
