from contextlib import contextmanager

from . import tables
from .core import _require_save, _sql, _write_transaction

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
        row = self._connection.get(tables.PlayerRecovery, user_id=user_id)
        if row is not None:
            return (row.stamina, row.stamina_anchor, row.bp, row.bp_anchor,
                    row.stamina_max, row.stamina_interval, row.bp_max, row.bp_interval)

    def save(self, user_id, stamina, stamina_anchor, bp, bp_anchor, policy):
        _require_save(self._connection, user_id)
        state = tables.PlayerRecovery
        self._connection.sync(state(user_id, stamina, stamina_anchor, bp, bp_anchor, *policy),
                              only=(state.stamina, state.stamina_anchor, state.bp, state.bp_anchor))

    def increase_stamina_cap(self, user_id, old_policy, new_cap):
        stamina_max, stamina_interval, bp_max, bp_interval = old_policy
        changed = self._connection.change(
            tables.PlayerRecovery, dict(stamina_max=new_cap), user_id=user_id,
            stamina_max=stamina_max, stamina_interval=stamina_interval, bp_max=bp_max, bp_interval=bp_interval
        ).rowcount
        if changed != 1:
            raise LookupError("recovery policy changed")

@contextmanager
def recovery_transaction(path):
    with _write_transaction(path) as connection:
        yield RecoveryTransaction(connection)
