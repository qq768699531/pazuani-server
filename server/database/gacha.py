from contextlib import contextmanager
from .core import _require_save, _sql, _write_transaction, connect
from .inventory import _add_character, _grace_capability, _starter_character
from .paths import DatabasePaths

def initialize_gacha(path):
    with _write_transaction(path) as connection:
        connection.execute(
            _sql("initialize_gacha_01")
        )
        if not isinstance(path, DatabasePaths):
            connection.execute(_sql("initialize_gacha_config"))
            connection.execute(_sql("initialize_gacha_config_default"))

def gacha_config(path):
    with connect(path) as connection:
        return connection.execute(_sql("gacha_config")).fetchone()

class GachaTransaction:
    def __init__(self, connection):
        self._connection = connection

    def grace_capability(self, character_id):
        return _grace_capability(self._connection, character_id)

    def definition_connection(self):
        return self._connection

    def config(self):
        return self._connection.execute(_sql("gacha_config")).fetchone()

    def previous_draw(self, user_id, request_id):
        return self._connection.execute(
            _sql("gachatransaction_previous_draw_01"),
            (user_id, request_id),
        ).fetchone()

    def starter_character(self, user_id):
        return _starter_character(self._connection, user_id)

    def first_owned_character(self, user_id, character_id):
        return self._connection.execute(
            _sql("gachatransaction_first_owned_character_01"),
            (user_id, character_id),
        ).fetchone()

    def inventory_capacity(self, user_id, character_id):
        return self._connection.execute(
            _sql("gachatransaction_inventory_capacity_01"), (character_id, user_id)
        ).fetchone()

    def add_character(self, user_id, character_id, serial_no, data):
        _add_character(self._connection, user_id, character_id, serial_no, data)

    def record_draw(self, user_id, request_id, count, result):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("gachatransaction_record_draw_01"),
            (user_id, request_id, count, result),
        )

@contextmanager
def gacha_transaction(path):
    with _write_transaction(path) as connection:
        yield GachaTransaction(connection)
