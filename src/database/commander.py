from . import tables
from .core import require_save
from .inventory import InventoryTransaction


class CommanderTransaction(InventoryTransaction):
    """玩家库存和恢复状态共用一次事务。"""

    def read(self, user_id):
        row = self.connection.get(tables.PlayerRecovery, user_id=user_id)
        if row is not None:
            return (row.stamina, row.stamina_anchor, row.bp, row.bp_anchor,
                    row.stamina_max, row.stamina_interval, row.bp_max, row.bp_interval)

    def save(self, user_id, stamina, stamina_anchor, bp, bp_anchor, policy):
        require_save(self.connection, user_id)
        state = tables.PlayerRecovery
        self.connection.sync(state(user_id, stamina, stamina_anchor, bp, bp_anchor, *policy),
                              only=(state.stamina, state.stamina_anchor, state.bp, state.bp_anchor))

    def increase_stamina_cap(self, user_id, old_policy, new_cap):
        stamina_max, stamina_interval, bp_max, bp_interval = old_policy
        changed = self.connection.change(
            tables.PlayerRecovery, dict(stamina_max=new_cap), user_id=user_id,
            stamina_max=stamina_max, stamina_interval=stamina_interval, bp_max=bp_max, bp_interval=bp_interval
        ).rowcount
        if changed != 1:
            raise LookupError("recovery policy changed")

    def update_recovery(self, user_id, stamina, stamina_anchor, bp, bp_anchor, stamina_max):
        self.connection.change(tables.PlayerRecovery,
                               dict(stamina=stamina, stamina_anchor=stamina_anchor, bp=bp,
                                    bp_anchor=bp_anchor, stamina_max=stamina_max), user_id=user_id)
