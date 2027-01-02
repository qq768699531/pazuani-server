from copy import deepcopy
from itertools import groupby

from sqlalchemy import func, select
from sqlalchemy.dialects.mysql import insert

from . import card_queries as cards
from . import core, player_queries, tables
from .inventory import (
    _character_value, _decode_character, _read_character, _update_character, _write_character_nodes, grace_capacity,
)
from .commander import CommanderTransaction
from .tables import (
    CharacterEncounters, CharacterFormationSlots as Slot, CharacterGraceCapabilities as Grace,
    CharacterInstances as Card, CharacterInventoryInitializations, DrawSerials, PlayerSaves,
    StarterSelections, StoredCharacters,
)


def _encounters(user):
    return select(DrawSerials.char_id).where(DrawSerials.user_id == user).union(
        select(CharacterEncounters.char_id).where(CharacterEncounters.user_id == user))


def _starter_state(user):
    save, choice, init = PlayerSaves, StarterSelections, CharacterInventoryInitializations
    return (select(save.character_id, choice.selection, init.user_id.is_not(None)).select_from(save)
            .outerjoin(choice, choice.user_id == save.user_id)
            .outerjoin(init, init.user_id == save.user_id).where(save.user_id == user))


class CharacterInventoryTransaction(CommanderTransaction):
    def grace_capability(self, character_id, *, shared=False):
        return grace_capacity(self.connection.reader(shared=True) if shared else self.connection, character_id)

    def starter_character(self, user_id):
        return self.connection.fetch(
            tables.PlayerSaves, tables.PlayerSaves.character_id, user_id=user_id).fetchone()

    def add_character(self, user_id, character_id, serial_no, data):
        connection = self.connection
        value, rows = _character_value(data, character_id, serial_no)
        connection.add(tables.CharacterInstances(user_id, character_id, serial_no, value['lv'], value['exp']))
        _write_character_nodes(connection, user_id, character_id, serial_no, rows)

    def record_serial(self, user_id, character_id, serial_no):
        connection = self.connection
        serial = insert(tables.DrawSerials.__table__).values(user_id=user_id, char_id=character_id, last_serial=serial_no)
        connection.execute(serial.on_duplicate_key_update(
            last_serial=func.greatest(tables.DrawSerials.last_serial, serial.inserted.last_serial)))

    def inventory_serials(self, user_id, character_id):
        return self.connection.execute(cards.inventory_serials(user_id, character_id)).fetchone()

    def retired_serial(self, user_id, character_id, serial_no):
        # GrantBatch 从 0 连续发号，消耗后保留最高序号。仓库中的实例仍属持有。
        issued = self.connection.execute(select(DrawSerials.last_serial).where(
            DrawSerials.user_id == user_id, DrawSerials.char_id == character_id,
            DrawSerials.last_serial >= serial_no)).fetchone()
        return issued is not None and not self.owns_character(user_id, character_id, serial_no)

    def character_settings(self, user_id, character_id):
        return self.connection.fetch(
                   tables.CharacterSettings, tables.CharacterSettings.auto_sell,
                   tables.CharacterSettings.auto_awake, user_id=user_id, char_id=character_id).fetchone()

    def earlier_stock_instances(self, user_id, character_id, serial):
        for (sn,) in self.connection.execute(select(Card.serial_no).where(
                Card.user_id == user_id, Card.char_id == character_id, Card.serial_no < serial,
                ~cards.stored(Card)).order_by(Card.serial_no)):
            yield _read_character(self.connection, user_id, character_id, sn)

    def in_storage(self, user_id, character_id, serial_no):
        return self.connection.exists(tables.StoredCharacters, user_id=user_id, char_id=character_id, serial_no=serial_no)

    def storage_size(self, user_id):
        query = select(func.count()).select_from(StoredCharacters).where(StoredCharacters.user_id == user_id)
        return self.connection.execute(query).fetchone()[0]

    def move_character(self, user_id, character_id, serial_no, *, store):
        if store:
            self.connection.add(tables.StoredCharacters(user_id, character_id, serial_no))
        else:
            self.connection.remove(tables.StoredCharacters, user_id=user_id, char_id=character_id, serial_no=serial_no)

    def owned_character(self, user_id, character_id, serial_no):
        return _read_character(self.connection, user_id, character_id, serial_no)

    def in_formation(self, user_id, character_id, serial_no):
        return self.connection.execute(select(Slot.position).where(
            Slot.user_id == user_id, Slot.char_id == character_id, Slot.serial_no == serial_no).limit(1)).fetchone() is not None

    def update_character(self, user_id, character_id, serial_no, data):
        _update_character(self.connection, user_id, character_id, serial_no, data)

    def delete_character(self, user_id, character_id, serial_no):
        changed = self.connection.remove(
                      tables.CharacterInstances, user_id=user_id, char_id=character_id, serial_no=serial_no).rowcount
        if changed != 1:
            raise LookupError("character instance unavailable")
        self.connection.remove(
            tables.CharacterInstanceNodes, user_id=user_id, char_id=character_id, serial_no=serial_no)

    def starter_selection(self, user_id):
        return player_queries.starter_selection(self.connection, user_id)

    def starter_state(self, user_id, *, current=False):
        # Concurrent INSERT IGNORE losers already hold shared locks on this row.
        # A locking read sees the committed winner without a lock upgrade.
        reader = self.connection.reader(shared=True) if current else self.connection.reader()
        return reader.execute(_starter_state(user_id)).fetchone()

    def create_save(self, user_id, character_id):
        return self.connection.create_save(user_id, character_id).rowcount

    def add_selection(self, user_id, selection):
        self.connection.add(tables.StarterSelections(user_id, selection))

    def start_tutorial(self, user_id):
        self.connection.add(tables.TutorialPending(user_id))

    def starter_inventory_initialized(self, user_id):
        return self.connection.exists(tables.CharacterInventoryInitializations, user_id=user_id)

    def mark_inventory_initialized(self, user_id):
        self.connection.add(tables.CharacterInventoryInitializations(user_id))

    def collection_ids(self, user_id):
        owned = {row[0] for row in self.connection.execute(select(Card.char_id).where(Card.user_id == user_id).distinct())}
        history = {row[0] for row in self.connection.execute(_encounters(user_id))}
        return owned, history

    def stock_ids(self, user_id):
        return {row[0] for row in self.connection.execute(select(Card.char_id).where(
            Card.user_id == user_id, ~cards.stored(Card)).distinct())}

    def character_stock(self, user_id, *, stored=False):
        rows = self.connection.execute(cards.stock(user_id, stored))
        return self.decode_instances(rows)

    @staticmethod
    def decode_instances(rows):
        stock = []
        for (char_id, serial, lv, exp), group in groupby(rows, key=lambda row: row[:4]):
            nodes = (row[4:] for row in group)
            stock.append((_decode_character(char_id, serial, (lv, exp), nodes), char_id, serial))
        return stock

    def character_count(self, user_id):
        return self.connection.execute(cards.stock_count(user_id)).fetchone()[0]

    def selected_formation(self, user_id):
        return self.connection.fetch(
                   tables.CharacterFormation, tables.CharacterFormation.equip_tbl_id, user_id=user_id).fetchone()

    def owns_character(self, user_id, character_id, serial_no):
        return self.connection.exists(tables.CharacterInstances, user_id=user_id, char_id=character_id, serial_no=serial_no)

    def insert_formation(self, user_id, table_id, slots):
        self.connection.add(tables.CharacterFormationTables(user_id, table_id))
        self._insert_slots(user_id, table_id, slots)

    def replace_formation(self, user_id, table_id, slots):
        self.connection.add(tables.CharacterFormationTables(user_id, table_id), ignore=True)
        self.connection.remove(tables.CharacterFormationSlots, user_id=user_id, tbl_id=table_id)
        self._insert_slots(user_id, table_id, slots)

    def _insert_slots(self, user_id, table_id, slots):
        self.connection.add_all(
            tables.CharacterFormationSlots(user_id, table_id, position,
                                           None if slot is None else slot["id"],
                                           None if slot is None else slot["sn"])
            for position, slot in enumerate(slots))

    def formation_exists(self, user_id, table_id):
        return self.connection.exists(tables.CharacterFormationTables, user_id=user_id, tbl_id=table_id)

    def select_formation(self, user_id, table_id):
        self.connection.sync(tables.CharacterFormation(user_id, table_id))

    def formation_data(self, user_id):
        rows = self.connection.execute(cards.slots(user_id)).fetchall()
        nodes = self.connection.execute(cards.formation_cards(user_id))
        instances = {(key, serial): data for data, key, serial in self.decode_instances(nodes)}
        # A single instance may occupy several tables. Each slot can be buffed independently.
        return [(table, pos, key, serial, deepcopy(instances.get((key, serial))))
                for table, pos, key, serial in rows]

    def grace_capabilities(self, user_id):
        return dict(self.connection.execute(select(Grace.char_id, Grace.max_slots).join_from(
            Card, Grace, Grace.char_id == Card.char_id).where(Card.user_id == user_id).distinct()))


def locked_star(tx, character_id):
    return core.session(tx).locked_star(character_id)
