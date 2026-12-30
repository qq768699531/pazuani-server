from contextlib import contextmanager
from copy import deepcopy
from itertools import groupby

from sqlalchemy import delete, false, func, select, update

from . import card_queries as cards
from . import tables
from .core import StorageConflict, _require_save, _write_transaction, connect
from .inventory import (
    InventoryTransaction, _add_character, _decode_character, _read_character, _starter_character, _update_character,
)
from .recovery import RecoveryTransaction
from .tables import (
    ActivityProgress, CharacterEncounters, CharacterFormationSlots as Slot, CharacterGraceCapabilities as Grace,
    CharacterInstances as Card, CharacterInventoryInitializations, DrawSerials, PlayerSaves, RestaurantState,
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


def collection_state(path, user_id):
    # Stored units remain owned. Read both sets from one snapshot without loading unit data.
    with character_inventory_transaction(path) as tx:
        if not tx.save_exists(user_id):
            return None
        return tx.collection_ids(user_id)


def read_character_settings(path, user_id, character_id, serial_no):
    with connect(path) as connection:
        return connection.execute(cards.settings(user_id, character_id, serial_no)).fetchone()


def update_character_settings(path, user_id, character_id, auto_sell, auto_awake):
    with _write_transaction(path) as connection:
        row = connection.execute(cards.settings(user_id, character_id, 0)).fetchone()
        if row is None or not row[1] or not row[2]:
            return False
        settings = tables.CharacterSettings
        connection.sync(settings(user_id, character_id, int(auto_sell), int(auto_awake)),
                        only=(settings.auto_sell, settings.auto_awake))
        return True


class CharacterInventoryTransaction(InventoryTransaction, RecoveryTransaction):
    def in_storage(self, user_id, character_id, serial_no):
        return self._connection.exists(tables.StoredCharacters, user_id=user_id, char_id=character_id, serial_no=serial_no)

    def storage_size(self, user_id):
        query = select(func.count()).select_from(StoredCharacters).where(StoredCharacters.user_id == user_id)
        return self._connection.execute(query).fetchone()[0]

    def move_character(self, user_id, character_id, serial_no, *, store):
        if store:
            self._connection.add(tables.StoredCharacters(user_id, character_id, serial_no))
        else:
            self._connection.remove(tables.StoredCharacters, user_id=user_id, char_id=character_id, serial_no=serial_no)

    def synthesis_character(self, user_id, character_id, serial_no, *, stored=False):
        if self.in_storage(user_id, character_id, serial_no) != stored:
            return None
        return _read_character(self._connection, user_id, character_id, serial_no)

    def synthesis_character_in_formation(self, user_id, character_id, serial_no):
        return self._connection.execute(select(Slot.position).where(
            Slot.user_id == user_id, Slot.char_id == character_id, Slot.serial_no == serial_no).limit(1)).fetchone() is not None

    def synthesis_update_character(self, user_id, character_id, serial_no, data):
        _update_character(self._connection, user_id, character_id, serial_no, data)

    def synthesis_delete_character(self, user_id, character_id, serial_no):
        changed = self._connection.remove(
                      tables.CharacterInstances, user_id=user_id, char_id=character_id, serial_no=serial_no).rowcount
        if changed != 1:
            raise LookupError("synthesis material unavailable")
        self._connection.remove(
            tables.CharacterInstanceNodes, user_id=user_id, char_id=character_id, serial_no=serial_no)

    def starter_selection(self, user_id):
        row = self._connection.get(tables.StarterSelections, user_id=user_id)
        return None if row is None else row.selection

    def initial_definitions(self):
        return self._connection.reader(shared=True)

    def starter_state(self, user_id, *, current=False):
        # Concurrent INSERT IGNORE losers already hold shared locks on this row.
        # A locking read sees the committed winner without a lock upgrade.
        reader = self._connection.reader(shared=True) if current else self._connection.reader()
        return reader.execute(_starter_state(user_id)).fetchone()

    def begin_starter_save(self, user_id, selection, character_id):
        # A concurrent insert may have completed since our snapshot. Only the
        # transaction which inserted the save may initialize its dependent rows.
        if self._connection.create_save(user_id, character_id).rowcount != 1:
            return False
        if selection is None:
            # Built-in helpers never played a tutorial or chose a starter.
            self._connection.add(tables.BuiltinHelpers(user_id))
            self._connection.add(tables.TutorialCompleted(user_id))
        else:
            self._connection.add(tables.TutorialPending(user_id))
            self._connection.add(tables.StarterSelections(user_id, selection))
        return True

    def starter_inventory_initialized(self, user_id):
        return self._connection.exists(tables.CharacterInventoryInitializations, user_id=user_id)

    def starter_character(self, user_id):
        return _starter_character(self._connection, user_id)

    def has_inventory_or_formation(self, user_id):
        models = (Card, tables.CharacterFormation, tables.CharacterFormationTables)
        return any(self._connection.execute(
            select(model.user_id).where(model.user_id == user_id).limit(1)).fetchone() for model in models)

    def add_character(self, user_id, character_id, serial_no, data):
        _add_character(self._connection, user_id, character_id, serial_no, data)

    def initialize_starter_formation(self, user_id, character_id, serial_no):
        if not self.owns_character(user_id, character_id, serial_no):
            raise StorageConflict("character not owned")
        self._connection.add(tables.CharacterFormationTables(user_id, 0))
        self._connection.add_all([
            tables.CharacterFormationSlots(user_id, 0, 0, character_id, serial_no),
            *(tables.CharacterFormationSlots(user_id, 0, pos, None, None) for pos in range(1, 5)),
        ])
        self._connection.add(tables.CharacterFormation(user_id, 0))
        self._connection.add(tables.CharacterInventoryInitializations(user_id))

    def collection_ids(self, user_id):
        owned = {row[0] for row in self._connection.execute(select(Card.char_id).where(Card.user_id == user_id).distinct())}
        history = {row[0] for row in self._connection.execute(_encounters(user_id))}
        return owned, history

    def evolution_candidates(self, user_id):
        return {row[0] for row in self._connection.execute(select(Card.char_id).where(
            Card.user_id == user_id, ~cards.stored(Card)).distinct())}

    def character_stock(self, user_id, *, stored=False):
        rows = self._connection.execute(cards.stock(user_id, stored))
        return self.decode_instances(rows)

    @staticmethod
    def decode_instances(rows):
        stock = []
        for (char_id, serial, lv, exp), group in groupby(rows, key=lambda row: row[:4]):
            nodes = (row[4:] for row in group)
            stock.append((_decode_character(char_id, serial, (lv, exp), nodes), char_id, serial))
        return stock

    def character_count(self, user_id):
        return self._connection.execute(cards.stock_count(user_id)).fetchone()[0]

    def selected_formation(self, user_id):
        return self._connection.fetch(
                   tables.CharacterFormation, tables.CharacterFormation.equip_tbl_id, user_id=user_id).fetchone()

    def owns_character(self, user_id, character_id, serial_no):
        if self.in_storage(user_id, character_id, serial_no):
            return False
        return self._connection.exists(tables.CharacterInstances, user_id=user_id, char_id=character_id, serial_no=serial_no)

    def replace_formation(self, user_id, table_id, slots):
        _require_save(self._connection, user_id)
        if any(slot is not None and not self.owns_character(user_id, slot["id"], slot["sn"])
               for slot in slots):
            raise StorageConflict("character not owned")
        if table_id == 0:
            # 指南 0.30：更换第一队总大将重置饱腹度，保留当天领奖记录。
            leader = (slots[0] if slots else None) or {}
            char, serial = leader.get("id"), leader.get("sn")
            before = select(Slot.char_id).where(cards.leader(user_id))
            unchanged = before.where(Slot.char_id.is_not_distinct_from(char),
                                     Slot.serial_no.is_not_distinct_from(serial)).exists()
            matching = unchanged if char is not None and serial is not None else false()
            self._connection.execute(update(RestaurantState).where(
                RestaurantState.user_id == user_id, ~unchanged).values(manpuku_rate=0))
            # 即使换回原实例，旧进店资格也不能复活。
            self._connection.execute(delete(ActivityProgress).where(
                ActivityProgress.user_id == user_id, ActivityProgress.metric.in_(("meal.leader", "meal.serial", "meal.inside")),
                ~matching))
        self._connection.add(tables.CharacterFormationTables(user_id, table_id), ignore=True)
        self._connection.remove(tables.CharacterFormationSlots, user_id=user_id, tbl_id=table_id)
        self._connection.add_all(
            tables.CharacterFormationSlots(user_id, table_id, position,
                                           None if slot is None else slot["id"],
                                           None if slot is None else slot["sn"])
            for position, slot in enumerate(slots))

    def formation_exists(self, user_id, table_id):
        return self._connection.exists(tables.CharacterFormationTables, user_id=user_id, tbl_id=table_id)

    def select_formation(self, user_id, table_id):
        if not self.formation_exists(user_id, table_id):
            raise StorageConflict("formation not found")
        self._connection.sync(tables.CharacterFormation(user_id, table_id))

    def formation_data(self, user_id):
        rows = self._connection.execute(cards.slots(user_id)).fetchall()
        nodes = self._connection.execute(cards.formation_cards(user_id))
        instances = {(key, serial): data for data, key, serial in self.decode_instances(nodes)}
        # A single instance may occupy several tables. Each slot can be buffed independently.
        return [(table, pos, key, serial, deepcopy(instances.get((key, serial))))
                for table, pos, key, serial in rows]

    def grace_capabilities(self, user_id):
        return dict(self._connection.execute(select(Grace.char_id, Grace.max_slots).join_from(
            Card, Grace, Grace.char_id == Card.char_id).where(Card.user_id == user_id).distinct()))


@contextmanager
def character_inventory_transaction(path, *, write=False, auto_commit=False):
    with connect(path) as connection:
        if write:
            connection.begin(write=True)
        if auto_commit:
            with connection:
                yield CharacterInventoryTransaction(connection)
        else:
            yield CharacterInventoryTransaction(connection)
