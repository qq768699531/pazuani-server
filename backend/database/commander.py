from contextlib import contextmanager
from .core import _write_transaction
from .recovery import RecoveryTransaction
from .inventory import InventoryTransaction

class CommanderTransaction(InventoryTransaction, RecoveryTransaction):
    pass

@contextmanager
def commander_transaction(path):
    with _write_transaction(path) as connection:
        yield CommanderTransaction(connection)
