from contextlib import contextmanager

from sqlalchemy import select, tuple_

from . import structured_values, tables
from .core import TUTORIAL_CLEAR, _require_save, _sql, connect


_CHARACTER_COLUMNS = ("char_id", "serial_no", "lv", "exp")


def normalize_character_uid(unit):
    # Local resource convention. Android LitJson rejects Int64 -> UInt64.
    model = unit["param"]["model_id"]
    if type(model) is not int or not 0 <= model < 2**31:
        raise ValueError("invalid character resource ID")
    unit["uid"] = model
    return unit


def _read_character(connection, user_id, character_id, serial_no):
    row = connection.get(tables.CharacterInstances, user_id=user_id, char_id=character_id, serial_no=serial_no)
    if row is None:
        return None
    nodes = connection.find(tables.CharacterInstanceNodes, order_by=(tables.CharacterInstanceNodes.node,),
                            user_id=user_id, char_id=character_id, serial_no=serial_no)
    return _decode_character(character_id, serial_no, (row.lv, row.exp),
                             ((n.node, n.parent, n.field, n.kind, n.value) for n in nodes))


def check_grace_capacity(connection, character_id, maximum):
    """Lock every owner, including storage. Bound the larger node reads by batch."""
    card, node = tables.CharacterInstances, tables.CharacterInstanceNodes
    owners = connection.fetch(card, order_by=(card.user_id, card.serial_no), char_id=character_id)
    while batch := owners.fetchmany(100):
        cards = list(card.rows(batch))
        nodes = {(row.user_id, row.serial_no): [] for row in cards}
        statement = (select(node).where(node.char_id == character_id,
                                        tuple_(node.user_id, node.serial_no).in_(nodes.keys()))
                     .order_by(node.user_id, node.serial_no, node.node))
        for row in node.rows(connection.execute(statement)):
            nodes[row.user_id, row.serial_no].append((row.node, row.parent, row.field, row.kind, row.value))
        for row in cards:
            instance = _decode_character(character_id, row.serial_no, (row.lv, row.exp),
                                         nodes[row.user_id, row.serial_no])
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
    connection.add_all(tables.CharacterInstanceNodes(user_id, character_id, serial_no, *row) for row in rows)


def _update_character(connection, user_id, character_id, serial_no, data):
    value, rows = _character_value(data, character_id, serial_no)
    changed = connection.change(
                  tables.CharacterInstances, dict(lv=value['lv'], exp=value['exp']), user_id=user_id,
                  char_id=character_id, serial_no=serial_no).rowcount
    if changed != 1:
        raise LookupError("character instance unavailable")
    connection.remove(tables.CharacterInstanceNodes, user_id=user_id, char_id=character_id, serial_no=serial_no)
    _write_character_nodes(connection, user_id, character_id, serial_no, rows)

def _starter_character(connection, user_id):
    return connection.fetch(tables.PlayerSaves, tables.PlayerSaves.character_id, user_id=user_id).fetchone()

def _add_character(connection, user_id, character_id, serial_no, data):
    _require_save(connection, user_id)
    value, rows = _character_value(data, character_id, serial_no)
    # A request may hold a catalog loaded before a concurrent publication.
    connection.check_grant_star(character_id, value["param"]["rarity_id"])
    connection.add(tables.CharacterInstances(user_id, character_id, serial_no, value['lv'], value['exp']))
    _write_character_nodes(connection, user_id, character_id, serial_no, rows)
    # INetReqDukan discovery survives consumption. Record every acquisition before commit.
    connection.execute(_sql("remember_draw_serial"), (user_id, character_id, serial_no))

def _grace_capability(connection, character_id):
    row = connection.fetch(
              tables.CharacterGraceCapabilities, tables.CharacterGraceCapabilities.max_slots,
              char_id=character_id).fetchone()
    return None if row is None else row[0]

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
        row = self._connection.get(tables.CommanderExperience, user_id=user_id)
        if row is None:
            return None
        value = row.experience
        if (not isinstance(value, str) or not value.isascii() or not value.isdecimal()
                or (len(value) > 1 and value[0] == "0")):
            raise ValueError("invalid stored commander experience")
        return int(value)

    def home_settings(self, user_id):
        row = self._connection.get(tables.PlayerHomeSettings, user_id=user_id)
        if row is None:
            return None
        return row.display_name, dict(msn=row.msn, neko=row.neko, bgno=row.bgno,
                                      fpno=row.fpno, reduced_flag=row.reduced_flag), [], []

    def create_home_settings(self, user_id, display_name, settings, descriptions, buttons):
        if descriptions != [] or buttons != []:
            raise ValueError("active home event mappings unavailable")
        _require_save(self._connection, user_id)
        self._connection.add(tables.PlayerHomeSettings(user_id, display_name, **settings))

    def update_home_settings(self, user_id, display_name, settings, descriptions, buttons):
        if descriptions != [] or buttons != []:
            raise ValueError("active home event mappings unavailable")
        changed = self._connection.change(tables.PlayerHomeSettings, dict(display_name=display_name, **settings),
                                          user_id=user_id)
        if changed.rowcount != 1:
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
        if conn.write:
            # Lock first login before allocating the account ID, including a new device.
            conn.execute(conn.statements["lock_login_device"], (device_id,))
            return conn.execute(conn.statements["bound_login_device"], (device_id,)).fetchone()
        return conn.fetch(
                   tables.MobageDevices, tables.MobageDevices.user_id, tables.MobageDevices.session_id,
                   device_id=device_id).fetchone()

    def mobage_login(self, device_id, user_id, session_id):
        self._connection.sync(tables.MobageDevices(device_id, user_id, session_id))

    def mobage_logout(self, device_id, session_id):
        return self._connection.execute(_sql("mobage_logout"), (device_id, session_id)).rowcount

    def account_display_name(self, user_id):
        row = self._connection.fetch(
                  tables.AccountDisplayNames, tables.AccountDisplayNames.display_name, user_id=user_id).fetchone()
        return None if row is None else row[0]

    def initialize_account_display_name(self, user_id, display_name):
        return self._connection.execute(
            _sql("account_display_name_initialize"), (user_id, display_name)).rowcount

    def tutorial_resource_use(self, user_id):
        return self._connection.fetch(
                   tables.TutorialResourceUses, tables.TutorialResourceUses.bp_after,
                   tables.TutorialResourceUses.damage, tables.TutorialResourceUses.medal_boost_rate,
                   user_id=user_id).fetchone()

    def tutorial_pending(self, user_id):
        return self._connection.exists(tables.TutorialPending, user_id=user_id)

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
            self._connection.add(tables.TutorialCompleted(user_id))
            self._connection.remove(tables.TutorialPending, user_id=user_id)
        else:
            self._connection.change(tables.TutorialPending, dict(progress=progress), user_id=user_id)
        return True

    def add_tutorial_topics(self, user_id, seen):
        if type(seen) is not int or not 0 <= seen < 2 ** 32:
            raise ValueError("invalid tutorial topics")
        return self._connection.execute(_sql("update_tutorial_topics_01"), (seen, user_id)).rowcount > 0

    def home_migration(self, user_id):
        row = self._connection.fetch(
                  tables.HomeStateMigrations, tables.HomeStateMigrations.snapshot_hash, user_id=user_id).fetchone()
        return None if row is None else row[0]

    def record_home_migration(self, user_id, snapshot_hash):
        self._connection.add(tables.HomeStateMigrations(user_id, snapshot_hash))

    def record_tutorial_resource_use(self, user_id, bp_after):
        _require_save(self._connection, user_id)
        self._connection.add(tables.TutorialResourceUses(user_id, bp_after, None, None))

    def record_tutorial_resource_result(self, user_id, damage, rate):
        self._connection.change(
            tables.TutorialResourceUses, dict(damage=damage, medal_boost_rate=rate), user_id=user_id)

    def initialize_commander_experience(self, user_id, value):
        if type(value) is not int or value < 0:
            raise ValueError("invalid commander experience")
        _require_save(self._connection, user_id)
        self._connection.add(tables.CommanderExperience(user_id, str(value)))

    def save_commander_experience(self, user_id, value):
        if type(value) is not int or value < 0:
            raise ValueError("invalid commander experience")
        changed = self._connection.change(tables.CommanderExperience, dict(experience=str(value)), user_id=user_id).rowcount
        if not changed:
            raise LookupError("commander experience unavailable")

    def evolution_items(self, user_id):
        return self._connection.fetch(
                   tables.EvolutionItems, tables.EvolutionItems.evo_item_id, tables.EvolutionItems.evo_item_num,
                   tables.EvolutionItems.entry_date, tables.EvolutionItems.ctgry_id,
                   tables.EvolutionItems.icon_id, tables.EvolutionItems.price, tables.EvolutionItems.anitama,
                   tables.EvolutionItems.evolveitem_name, tables.EvolutionItems.evolveitem_message,
                   tables.EvolutionItems.got_flag, order_by=(tables.EvolutionItems.evo_item_id,), user_id=user_id).fetchall()

    def evolution_item_sale_data(self, user_id, item_id):
        return self._connection.fetch(
                   tables.EvolutionItems, tables.EvolutionItems.evo_item_num, tables.EvolutionItems.price,
                   tables.EvolutionItems.anitama, user_id=user_id, evo_item_id=item_id).fetchone()

    def ensure_wallet(self, user_id):
        _require_save(self._connection, user_id)
        self._connection.add(tables.PlayerWallets(user_id, 0, 0), ignore=True)

    def wallet_balance(self, user_id):
        return self._connection.fetch(
                   tables.PlayerWallets, tables.PlayerWallets.money, tables.PlayerWallets.anitama,
                   user_id=user_id).fetchone()

    def create_wallet(self, user_id, money, anitama):
        _require_save(self._connection, user_id)
        self._connection.add(tables.PlayerWallets(user_id, money, anitama))

    def deduct_evolution_items(self, user_id, item_id, num):
        self._connection.execute(
            _sql("inventorytransaction_deduct_evolution_items_01"), (num, user_id, item_id),
        )

    def update_wallet_balance(self, user_id, money, anitama):
        self._connection.change(tables.PlayerWallets, dict(money=money, anitama=anitama), user_id=user_id)

    def remove_wallet(self, user_id):
        self._connection.remove(tables.PlayerWallets, user_id=user_id)

    def story_gift_claims(self, user_id, adv_part_id, event_type):
        return self._connection.fetch(
                   tables.StoryGiftClaims, tables.StoryGiftClaims.gift_id, tables.StoryGiftClaims.gift_hash,
                   user_id=user_id, adv_part_id=adv_part_id, event_type=event_type).fetchall()

    def story_gift_claim(self, key):
        return self._connection.execute(
            _sql("inventorytransaction_story_gift_claim_01"), key
        ).fetchone()

    def evolution_item_details(self, user_id, item_id):
        return self._connection.fetch(
                   tables.EvolutionItems, tables.EvolutionItems.evo_item_num, tables.EvolutionItems.ctgry_id,
                   tables.EvolutionItems.icon_id, tables.EvolutionItems.price, tables.EvolutionItems.anitama,
                   tables.EvolutionItems.evolveitem_name, tables.EvolutionItems.evolveitem_message,
                   user_id=user_id, evo_item_id=item_id).fetchone()

    def set_gift_item_count(self, user_id, item_id, count):
        self._connection.change(
            tables.EvolutionItems, dict(evo_item_num=count, got_flag=1), user_id=user_id, evo_item_id=item_id)

    def add_gift_item(self, user_id, item_id, count, timestamp, properties):
        _require_save(self._connection, user_id)
        self._connection.add(tables.EvolutionItems(user_id, item_id, count, timestamp, *properties, got_flag=1))

    def record_story_gift_claim(self, key, gift_hash):
        _require_save(self._connection, key[0])
        self._connection.add(tables.StoryGiftClaims(*key, gift_hash))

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
