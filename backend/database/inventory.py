from contextlib import contextmanager
from .core import TUTORIAL_CLEAR, _require_save, _sql, connect
from . import structured_values

_CHARACTER_COLUMNS = ("char_id", "serial_no", "lv", "exp")


def normalize_character_uid(unit):
    # Local resource convention. Android LitJson rejects Int64 -> UInt64.
    model = unit["param"]["model_id"]
    if type(model) is not int or not 0 <= model < 2**31:
        raise ValueError("invalid character resource ID")
    unit["uid"] = model
    return unit


def _read_character(connection, user_id, character_id, serial_no):
    row = connection.execute(_sql("synthesis_character"), (user_id, character_id, serial_no)).fetchone()
    if row is None:
        return None
    nodes = connection.execute(
        _sql("select_character_nodes"), (user_id, character_id, serial_no)).fetchall()
    return _decode_character(character_id, serial_no, row, nodes)


def check_grace_capacity(connection, character_id, maximum):
    """Lock every owner, including storage. Bound the larger node reads by batch."""
    owners = connection.execute(_sql("grace_instances"), (character_id,))
    while batch := owners.fetchmany(100):
        nodes = {(user, serial): [] for user, serial, _, _ in batch}
        pairs = ",".join("(?,?)" for _ in nodes)
        args = (character_id, *(item for pair in nodes for item in pair))
        rows = connection.execute(
            "SELECT user_id, serial_no, node, parent, field, kind, value FROM character_instance_nodes "
            f"WHERE char_id=? AND (user_id, serial_no) IN ({pairs}) ORDER BY user_id, serial_no, node", args)
        for user, serial, *node in rows:
            nodes[user, serial].append(node)
        for user, serial, level, experience in batch:
            instance = _decode_character(character_id, serial, (level, experience), nodes[user, serial])
            slots = instance.get("grace_num", 0)
            if type(slots) is not int or slots < 0:
                raise ValueError("invalid owned instance grace count")
            if slots > maximum:
                raise ValueError("grace capability is below an owned instance")


def _decode_character(character_id, serial_no, row, nodes):
    value = structured_values.unflatten(
        nodes, dict(zip(_CHARACTER_COLUMNS, (character_id, serial_no, *row))))
    if (not isinstance(value, dict)
            or any(type(value.get(key)) is not int or value[key] != expected
                   for key, expected in zip(_CHARACTER_COLUMNS, (character_id, serial_no, *row)))):
        raise ValueError("invalid stored character fields")
    if "uid" in value or "costume_change_id" in value:
        normalize_character_uid(value)
    return value


def _character_value(data, character_id, serial_no):
    value = data
    if (not isinstance(value, dict) or value.get("char_id") != character_id
            or value.get("serial_no") != serial_no or type(value.get("lv")) is not int
            or type(value.get("exp")) is not int):
        raise ValueError("invalid character instance identity")
    return value, structured_values.flatten(value, _CHARACTER_COLUMNS)


def _write_character_nodes(connection, user_id, character_id, serial_no, rows):
    connection.executemany(_sql("insert_character_node"),
                           ((user_id, character_id, serial_no, *row) for row in rows))


def _update_character(connection, user_id, character_id, serial_no, data):
    value, rows = _character_value(data, character_id, serial_no)
    changed = connection.execute(_sql("synthesis_update_character"),
                                 (value["lv"], value["exp"], user_id, character_id, serial_no)).rowcount
    if changed != 1:
        raise LookupError("character instance unavailable")
    connection.execute(_sql("delete_character_nodes"), (user_id, character_id, serial_no))
    _write_character_nodes(connection, user_id, character_id, serial_no, rows)

def _starter_character(connection, user_id):
    return connection.execute(
        _sql("_starter_character_01"), (user_id,)
    ).fetchone()

def _add_character(connection, user_id, character_id, serial_no, data):
    _require_save(connection, user_id)
    value, rows = _character_value(data, character_id, serial_no)
    # A request may hold a catalog loaded before a concurrent publication.
    if getattr(connection, "mysql", False):
        connection.check_grant_star(character_id, value["param"]["rarity_id"])
    connection.execute(
        _sql("_add_character_01"),
        (user_id, character_id, serial_no, value["lv"], value["exp"]),
    )
    _write_character_nodes(connection, user_id, character_id, serial_no, rows)
    # INetReqDukan discovery survives consumption. Record every acquisition before commit.
    connection.execute(_sql("remember_draw_serial"), (user_id, character_id, serial_no))

def _grace_capability(connection, character_id):
    row = connection.execute(_sql("character_grace_capability"), (character_id,)).fetchone()
    return None if row is None else row[0]

def initialize_evolution_inventory(path):
    with connect(path) as connection:
        connection.execute(
            _sql("initialize_evolution_inventory_01")
        )
        connection.commit()

def initialize_story_gifts(path):
    with connect(path) as connection:
        connection.execute(
            _sql("initialize_story_gifts_01")
        )
        connection.commit()

class InventoryTransaction:
    def __init__(self, connection):
        self._connection = connection

    def grace_capability(self, character_id):
        return _grace_capability(self._connection, character_id)

    def definition_connection(self):
        return self._connection

    def save_exists(self, user_id):
        return self._connection.execute(
            _sql("_require_save_01"), (user_id,)
        ).fetchone() is not None

    def commander_experience(self, user_id):
        row = self._connection.execute(_sql("commander_experience_read"), (user_id,)).fetchone()
        if row is None:
            return None
        value = row[0]
        if (not isinstance(value, str) or not value.isascii() or not value.isdecimal()
                or (len(value) > 1 and value[0] == "0")):
            raise ValueError("invalid stored commander experience")
        return int(value)

    def home_settings(self, user_id):
        row = self._connection.execute(_sql("home_settings_read"), (user_id,)).fetchone()
        if row is None:
            return None
        return row[0], dict(zip(("msn", "neko", "bgno", "fpno", "reduced_flag"), row[1:])), [], []

    def create_home_settings(self, user_id, display_name, settings, descriptions, buttons):
        if descriptions != [] or buttons != []:
            raise ValueError("active home event mappings unavailable")
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("home_settings_insert"),
            (user_id, display_name, *(settings[key] for key in ("msn", "neko", "bgno", "fpno", "reduced_flag"))))

    def update_home_settings(self, user_id, display_name, settings, descriptions, buttons):
        if descriptions != [] or buttons != []:
            raise ValueError("active home event mappings unavailable")
        changed = self._connection.execute(
            _sql("home_settings_update"),
            (display_name, *(settings[key] for key in ("msn", "neko", "bgno", "fpno", "reduced_flag")), user_id)
        ).rowcount
        if changed != 1:
            raise LookupError("home settings unavailable")

    def initialize_home_display_name(self, user_id, display_name):
        return self._connection.execute(
            _sql("home_display_name_initialize"), (display_name, user_id)).rowcount

    def create_mobage_account(self):
        cursor = self._connection.execute(_sql("create_mobage_account"))
        if not cursor.rowcount:
            raise LookupError("Mobage user ID range exhausted")
        return str(cursor.lastrowid)

    def mobage_device(self, device_id):
        conn = self._connection
        if getattr(conn, "mysql", False) and conn.write:
            # Lock first login before allocating the account ID, including a new device.
            conn.execute(conn.statements["lock_login_device"], (device_id,))
            return conn.execute(conn.statements["bound_login_device"], (device_id,)).fetchone()
        return conn.execute(_sql("mobage_device"), (device_id,)).fetchone()

    def mobage_login(self, device_id, user_id, session_id):
        self._connection.execute(_sql("mobage_login"), (device_id, user_id, session_id))

    def mobage_logout(self, device_id, session_id):
        return self._connection.execute(_sql("mobage_logout"), (device_id, session_id)).rowcount

    def account_display_name(self, user_id):
        row = self._connection.execute(
            _sql("account_display_name_read"), (user_id,)).fetchone()
        return None if row is None else row[0]

    def initialize_account_display_name(self, user_id, display_name):
        return self._connection.execute(
            _sql("account_display_name_initialize"), (user_id, display_name)).rowcount

    def tutorial_resource_use(self, user_id):
        return self._connection.execute(_sql("tutorial_resource_use_read"), (user_id,)).fetchone()

    def tutorial_pending(self, user_id):
        return self._connection.execute(_sql("tutorial_pending_01"), (user_id,)).fetchone() is not None

    def tutorial_state(self, user_id):
        return self._connection.execute(_sql("tutorial_management_state"), (user_id,)).fetchone()

    def advance_tutorial_progress(self, user_id, progress):
        if type(progress) is not int or not 0 <= progress <= TUTORIAL_CLEAR:
            raise ValueError("invalid tutorial progress")
        state = self.tutorial_state(user_id)
        if state is None:
            return False
        pending, completed, _ = state
        if completed:
            return progress == TUTORIAL_CLEAR
        if pending is None or progress < pending:
            return False
        if progress == TUTORIAL_CLEAR:
            self._connection.execute(_sql("update_tutorial_progress_02"), (user_id,))
            self._connection.execute(_sql("update_tutorial_progress_03"), (user_id,))
        else:
            self._connection.execute(_sql("update_tutorial_progress_04"), (progress, user_id))
        return True

    def add_tutorial_topics(self, user_id, seen):
        if type(seen) is not int or not 0 <= seen < 2 ** 32:
            raise ValueError("invalid tutorial topics")
        return self._connection.execute(_sql("update_tutorial_topics_01"), (seen, user_id)).rowcount > 0

    def home_migration(self, user_id):
        row = self._connection.execute(_sql("home_migration_read"), (user_id,)).fetchone()
        return None if row is None else row[0]

    def record_home_migration(self, user_id, snapshot_hash):
        self._connection.execute(_sql("home_migration_insert"), (user_id, snapshot_hash))

    def record_tutorial_resource_use(self, user_id, bp_after):
        _require_save(self._connection, user_id)
        self._connection.execute(_sql("tutorial_resource_use_insert"), (user_id, bp_after))

    def record_tutorial_resource_result(self, user_id, damage, rate):
        self._connection.execute(_sql("tutorial_resource_use_result"), (damage, rate, user_id))

    def initialize_commander_experience(self, user_id, value):
        if type(value) is not int or value < 0:
            raise ValueError("invalid commander experience")
        _require_save(self._connection, user_id)
        self._connection.execute(_sql("commander_experience_insert"), (user_id, str(value)))

    def save_commander_experience(self, user_id, value):
        if type(value) is not int or value < 0:
            raise ValueError("invalid commander experience")
        changed = self._connection.execute(
            _sql("commander_experience_update"), (str(value), user_id)
        ).rowcount
        if not changed:
            raise LookupError("commander experience unavailable")

    def evolution_items(self, user_id):
        return self._connection.execute(
            _sql("inventorytransaction_evolution_items_01"),
            (user_id,),
        ).fetchall()

    def evolution_item_sale_data(self, user_id, item_id):
        return self._connection.execute(
            _sql("inventorytransaction_evolution_item_sale_data_01"), (user_id, item_id),
        ).fetchone()

    def ensure_wallet(self, user_id):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("inventorytransaction_ensure_wallet_01"),
            (user_id,),
        )

    def wallet_balance(self, user_id):
        return self._connection.execute(
            _sql("inventorytransaction_wallet_balance_01"), (user_id,)
        ).fetchone()

    def create_wallet(self, user_id, money, anitama):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("inventorytransaction_create_wallet_01"),
            (user_id, money, anitama)
        )

    def deduct_evolution_items(self, user_id, item_id, num):
        self._connection.execute(
            _sql("inventorytransaction_deduct_evolution_items_01"), (num, user_id, item_id),
        )

    def update_wallet_balance(self, user_id, money, anitama):
        self._connection.execute(
            _sql("inventorytransaction_update_wallet_balance_01"),
            (money, anitama, user_id),
        )

    def remove_wallet(self, user_id):
        self._connection.execute(_sql("inventorytransaction_remove_wallet_01"), (user_id,))

    def story_gift_claims(self, user_id, adv_part_id, event_type):
        return self._connection.execute(
            _sql("inventorytransaction_story_gift_claims_01"),
            (user_id, adv_part_id, event_type),
        ).fetchall()

    def story_gift_claim(self, key):
        return self._connection.execute(
            _sql("inventorytransaction_story_gift_claim_01"), key
        ).fetchone()

    def evolution_item_details(self, user_id, item_id):
        return self._connection.execute(
            _sql("inventorytransaction_evolution_item_details_01"),
            (user_id, item_id),
        ).fetchone()

    def set_gift_item_count(self, user_id, item_id, count):
        self._connection.execute(
            _sql("inventorytransaction_set_gift_item_count_01"), (count, user_id, item_id),
        )

    def add_gift_item(self, user_id, item_id, count, timestamp, properties):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("inventorytransaction_add_gift_item_01"),
            (user_id, item_id, count, timestamp, *properties),
        )

    def record_story_gift_claim(self, key, gift_hash):
        _require_save(self._connection, key[0])
        self._connection.execute(
            _sql("inventorytransaction_record_story_gift_claim_01"), (*key, gift_hash)
        )

    def commit(self):
        self._connection.commit()

@contextmanager
def inventory_transaction(path, *, write=False, snapshot=False):
    with connect(path) as connection:
        if write:
            connection.execute(_sql("begin_write_transaction"))
        elif snapshot:
            connection.execute(_sql("inventory_transaction_01"))
        yield InventoryTransaction(connection)
