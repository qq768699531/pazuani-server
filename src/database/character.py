from copy import deepcopy
from .core import StorageConflict
from itertools import groupby
from contextlib import contextmanager
from .core import _require_save, _sql, _write_transaction, connect, shared_reader, snapshot_reader
from .recovery import RecoveryTransaction
from .inventory import InventoryTransaction, _add_character, _starter_character, _read_character, _update_character, _decode_character

def initialize_character_inventory(path):
    with connect(path) as connection:
        connection.executescript(_sql("initialize_character_inventory_01"))
        connection.execute(_sql("initialize_draw_serials"))
        connection.execute(_sql("initialize_character_encounters"))
        connection.execute(_sql("initialize_character_settings"))
        connection.executescript(_sql("initialize_restaurant_01"))
        connection.commit()


def collection_state(path, user_id):
    # Stored units remain owned. Read both sets from one snapshot without loading unit data.
    with character_inventory_transaction(path, snapshot=True) as tx:
        if not tx.save_exists(user_id):
            return None
        return tx.collection_ids(user_id)


def read_character_settings(path, user_id, character_id, serial_no):
    with connect(path) as connection:
        return connection.execute(
            _sql("read_character_settings"),
            (character_id, serial_no, character_id, user_id),
        ).fetchone()

def update_character_settings(path, user_id, character_id, auto_sell, auto_awake):
    with _write_transaction(path) as connection:
        row = connection.execute(_sql("read_character_settings"),
                                 (character_id, 0, character_id, user_id)).fetchone()
        if row is None or not row[1] or not row[2]:
            return False
        connection.execute(_sql("update_character_settings"),
                           (user_id, character_id, int(auto_sell), int(auto_awake)))
        return True

class CharacterInventoryTransaction(InventoryTransaction, RecoveryTransaction):
    def training_state(self, user):
        return self._connection.execute(_sql("training_state"), (user,)).fetchone() or (None, 0)

    def in_storage(self, user_id, character_id, serial_no):
        return self._connection.execute(_sql("in_storage"), (user_id, character_id, serial_no)).fetchone() is not None

    def storage_size(self, user_id):
        return self._connection.execute(_sql("storage_size"), (user_id,)).fetchone()[0]

    def move_character(self, user_id, character_id, serial_no, *, store):
        statement = "store_character" if store else "retrieve_character"
        self._connection.execute(_sql(statement), (user_id, character_id, serial_no))

    def synthesis_character(self, user_id, character_id, serial_no, *, stored=False):
        if self.in_storage(user_id, character_id, serial_no) != stored:
            return None
        return _read_character(self._connection, user_id, character_id, serial_no)

    def synthesis_character_in_formation(self, user_id, character_id, serial_no):
        return self._connection.execute(
            _sql("synthesis_character_in_formation"),
            (user_id, character_id, serial_no)).fetchone() is not None

    def synthesis_update_character(self, user_id, character_id, serial_no, data):
        _update_character(self._connection, user_id, character_id, serial_no, data)

    def synthesis_delete_character(self, user_id, character_id, serial_no):
        changed = self._connection.execute(
            _sql("synthesis_delete_character"), (user_id, character_id, serial_no)).rowcount
        if changed != 1:
            raise LookupError("synthesis material unavailable")
        self._connection.execute(_sql("delete_character_nodes"), (user_id, character_id, serial_no))

    def starter_selection(self, user_id):
        row = self._connection.execute(_sql("starter_selection"), (user_id,)).fetchone()
        return None if row is None else row[0]

    def initial_definitions(self):
        return shared_reader(self._connection)

    def starter_state(self, user_id, *, current=False):
        # Concurrent INSERT IGNORE losers already hold shared locks on this row.
        # A locking read sees the committed winner without a lock upgrade.
        reader = shared_reader(self._connection) if current else snapshot_reader(self._connection)
        return reader.execute(_sql("starter_state"), (user_id,)).fetchone()

    def begin_starter_save(self, user_id, selection, character_id):
        # A concurrent insert may have completed since our snapshot. Only the
        # transaction which inserted the save may initialize its dependent rows.
        if self._connection.execute(_sql("create_save_01"), (user_id, character_id)).rowcount != 1:
            return False
        if selection is None:
            # Built-in helpers never played a tutorial or chose a starter.
            self._connection.execute(_sql("add_builtin_helper"), (user_id,))
            self._connection.execute(_sql("update_tutorial_progress_02"), (user_id,))
        else:
            self._connection.execute(_sql("create_save_02"), (user_id,))
            self._connection.execute(_sql("create_starter_selection"), (user_id, selection))
        return True

    def starter_inventory_initialized(self, user_id):
        return self._connection.execute(
            _sql("characterinventorytransaction_starter_inventory_initialized_01"), (user_id,)
        ).fetchone() is not None

    def starter_character(self, user_id):
        return _starter_character(self._connection, user_id)

    def has_inventory_or_formation(self, user_id):
        for table in ("character_instances", "character_formation",
                      "character_formation_tables"):
            if self._connection.execute(
                _sql("has_inventory_" + table), (user_id,)
            ).fetchone():
                return True
        return False

    def add_character(self, user_id, character_id, serial_no, data):
        _add_character(self._connection, user_id, character_id, serial_no, data)

    def initialize_starter_formation(self, user_id, character_id, serial_no):
        if not self.owns_character(user_id, character_id, serial_no):
            raise StorageConflict("character not owned")
        self._connection.execute(_sql("characterinventorytransaction_initialize_starter_formation_01"), (user_id,))
        self._connection.execute(
            _sql("characterinventorytransaction_initialize_starter_formation_02"),
            (user_id, character_id, serial_no),
        )
        for position in range(1, 5):
            self._connection.execute(
                _sql("characterinventorytransaction_initialize_starter_formation_03"),
                (user_id, position),
            )
        self._connection.execute(_sql("characterinventorytransaction_initialize_starter_formation_04"), (user_id,))
        self._connection.execute(_sql("characterinventorytransaction_initialize_starter_formation_05"), (user_id,))

    def collection_ids(self, user_id):
        owned = {row[0] for row in self._connection.execute(_sql("collection_owned"), (user_id,))}
        history = {row[0] for row in self._connection.execute(_sql("collection_history"), (user_id,))}
        return owned, history

    def evolution_candidates(self, user_id):
        return {row[0] for row in self._connection.execute(_sql("evolution_candidates"), (user_id,))}

    def character_stock(self, user_id, *, stored=False):
        rows = self._connection.execute(
            _sql("characterinventorytransaction_character_stock_01"), (user_id, stored))
        return self.decode_instances(rows)

    @staticmethod
    def decode_instances(rows):
        stock = []
        for (char_id, serial, lv, exp), group in groupby(rows, key=lambda row: row[:4]):
            nodes = (row[4:] for row in group)
            stock.append((_decode_character(char_id, serial, (lv, exp), nodes), char_id, serial))
        return stock

    def character_count(self, user_id):
        return self._connection.execute(
            _sql("characterinventorytransaction_character_count_01"), (user_id,)
        ).fetchone()[0]

    def selected_formation(self, user_id):
        return self._connection.execute(
            _sql("characterinventorytransaction_selected_formation_01"), (user_id,)
        ).fetchone()

    def owns_character(self, user_id, character_id, serial_no):
        if self.in_storage(user_id, character_id, serial_no):
            return False
        return self._connection.execute(
            _sql("characterinventorytransaction_owns_character_01"),
            (user_id, character_id, serial_no),
        ).fetchone() is not None

    def replace_formation(self, user_id, table_id, slots):
        _require_save(self._connection, user_id)
        if any(slot is not None and not self.owns_character(user_id, slot["id"], slot["sn"])
               for slot in slots):
            raise StorageConflict("character not owned")
        if table_id == 0:
            # 指南 0.30：更换第一队总大将重置饱腹度，保留当天领奖记录。
            leader = (slots[0] if slots else None) or {}
            identity = (user_id, leader.get("id"), leader.get("sn"))
            self._connection.execute(_sql("reset_changed_restaurant_leader"), identity)
            # 即使换回原实例，旧进店资格也不能复活。
            self._connection.execute(_sql("invalidate_restaurant_visit"), identity)
        self._connection.execute(
            _sql("characterinventorytransaction_replace_formation_01"), (user_id, table_id)
        )
        self._connection.execute(
            _sql("characterinventorytransaction_replace_formation_02"),
            (user_id, table_id),
        )
        for position, slot in enumerate(slots):
            self._connection.execute(
                _sql("characterinventorytransaction_replace_formation_03"),
                (user_id, table_id, position, None if slot is None else slot["id"],
                 None if slot is None else slot["sn"]),
            )

    def formation_exists(self, user_id, table_id):
        return self._connection.execute(
            _sql("characterinventorytransaction_formation_exists_01"),
            (user_id, table_id),
        ).fetchone() is not None

    def select_formation(self, user_id, table_id):
        if not self.formation_exists(user_id, table_id):
            raise StorageConflict("formation not found")
        self._connection.execute(
            _sql("characterinventorytransaction_select_formation_01"),
            (user_id, table_id),
        )

    def formation_data(self, user_id):
        rows = self._connection.execute(
            _sql("characterinventorytransaction_formation_data_01"), (user_id,)
        ).fetchall()
        nodes = self._connection.execute(_sql("formation_instances"), (user_id,))
        instances = {(key, serial): data for data, key, serial in self.decode_instances(nodes)}
        # A single instance may occupy several tables. Each slot can be buffed independently.
        return [(table, pos, key, serial, deepcopy(instances.get((key, serial))))
                for table, pos, key, serial in rows]

    def grace_capabilities(self, user_id):
        return dict(self._connection.execute(_sql("owned_grace_capabilities"), (user_id,)))


@contextmanager
def character_inventory_transaction(path, *, write=False, snapshot=False, auto_commit=False):
    with connect(path) as connection:
        if write:
            connection.execute(_sql("begin_write_transaction"))
        elif snapshot:
            connection.execute(_sql("inventory_transaction_01"))
        if auto_commit:
            with connection:
                yield CharacterInventoryTransaction(connection)
        else:
            yield CharacterInventoryTransaction(connection)
