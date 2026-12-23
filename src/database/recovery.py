from contextlib import contextmanager
from .core import _require_save, _sql, _write_transaction, connect

def initialize_recovery(path):
    with connect(path) as connection:
        connection.execute(
            _sql("initialize_recovery_01")
        )
        connection.commit()

class RecoveryTransaction:
    def __init__(self, connection):
        self._connection = connection

    def initial_bp(self, user_id):
        return self._connection.execute(
            _sql("recoverytransaction_initial_bp_01"), (user_id,)
        ).fetchone()

    def save_exists(self, user_id):
        return self._connection.execute(
            _sql("_require_save_01"), (user_id,)
        ).fetchone() is not None

    def read(self, user_id):
        return self._connection.execute(
            _sql("recoverytransaction_read_01"), (user_id,)
        ).fetchone()

    def save(self, user_id, stamina, stamina_anchor, bp, bp_anchor, policy):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("recoverytransaction_save_01"),
            (user_id, stamina, stamina_anchor, bp, bp_anchor, *policy)
        )

    def increase_stamina_cap(self, user_id, old_policy, new_cap):
        changed = self._connection.execute(
            _sql("recoverytransaction_increase_stamina_cap"), (new_cap, user_id, *old_policy)
        ).rowcount
        if changed != 1:
            raise LookupError("recovery policy changed")

@contextmanager
def recovery_transaction(path):
    with _write_transaction(path) as connection:
        yield RecoveryTransaction(connection)
