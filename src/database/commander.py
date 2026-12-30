from contextlib import contextmanager

from . import tables
from .core import _sql, _write_transaction
from .recovery import RecoveryTransaction
from .inventory import InventoryTransaction

class CommanderTransaction(InventoryTransaction, RecoveryTransaction):
    def training_state(self, user):
        return self._connection.fetch(
                   tables.TrainingRuns, tables.TrainingRuns.active_key, tables.TrainingRuns.clears, user_id=user).fetchone() or (None, 0)

    def start_training(self, user, key):
        self._connection.execute(_sql("training_start"), (user, key))

    def clear_training(self, user):
        if not self._connection.execute(_sql("training_clear"), (user,)).rowcount:
            raise LookupError("no active battle")

@contextmanager
def commander_transaction(path):
    with _write_transaction(path) as connection:
        yield CommanderTransaction(connection)
