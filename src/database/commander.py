from contextlib import contextmanager

from .core import _write_transaction
from .inventory import InventoryTransaction
from .recovery import RecoveryTransaction


class CommanderTransaction(InventoryTransaction, RecoveryTransaction):
    """玩家库存和恢复状态共用一次事务。"""


@contextmanager
def commander_transaction(path):
    with _write_transaction(path) as connection:
        yield CommanderTransaction(connection)
