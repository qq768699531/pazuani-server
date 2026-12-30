from sqlalchemy import case, select, update

from . import core
from . import structured_values, tables
from .activities import Activities
from .core import require_save
from .tables import DrawMembers, DrawPoolConfig as PoolConfig, DrawRosters as Roster


def boss_offer(connection):
    return connection.fetch(tables.BossOffer, tables.BossOffer.price, tables.BossOffer.stock, id=1).fetchone() or (None, None)


def set_boss_offer(connection, price, stock):
    connection.remove(tables.BossOffer, id=1)
    connection.add(tables.BossOffer(1, price, stock))


def _close_empty(shared):
    kind = case(shared, value=PoolConfig.kind, else_=PoolConfig.kind)
    members = select(DrawMembers.kind).where(DrawMembers.kind == kind).exists()
    return update(PoolConfig).where(PoolConfig.enabled == 1, ~members).values(enabled=0)


def roster_keys(connection, prefix):
    return connection.execute(select(Roster.kind).where(Roster.kind.startswith(prefix)))


def advance(connection, key, expected):
    stmt = update(Roster).where(Roster.kind == key, Roster.revision == expected).values(revision=Roster.revision + 1)
    return connection.execute(stmt).rowcount


def config(connection, kind):
    row = connection.get(tables.DrawPoolConfig, kind=kind)
    if not row:
        raise LookupError("draw configuration unavailable")
    return row


def close_shared_pools(connection, kinds):
    connection.change_many(tables.DrawPoolConfig, (tables.DrawPoolConfig.enabled,), [(0, kind) for kind in kinds])


def draw_weights(connection, kind):
    return dict(connection.fetch(
        DrawMembers, DrawMembers.char_id, DrawMembers.weight,
        order_by=(DrawMembers.sequence_no,), kind=kind))


def boss_configuration(connection):
    # Keep the same acquisition order for readers and editors.
    settings = config(connection, "boss")
    return settings, draw_weights(connection, "boss"), boss_offer(connection)


def read_configs(connection):
    return {row.kind: row for row in connection.find(
        tables.DrawPoolConfig, order_by=(tables.DrawPoolConfig.sequence_no,))}


def configs(path):
    with core.transaction(path, write=False) as connection:
        return read_configs(connection)


class GachaTransaction(Activities):
    def previous_draw(self, user_id, request_id):
        # Serialize retries on the existing player row before looking for a new receipt.
        require_save(self.connection, user_id)
        row = self.connection.fetch(
                  tables.GachaDraws, tables.GachaDraws.count, tables.GachaDraws.id, user_id=user_id,
                  request_id=request_id).fetchone()
        if row is None:
            return None
        result = structured_values.unflatten(
            self.connection.fetch(
                tables.GachaResultNodes, tables.GachaResultNodes.node, tables.GachaResultNodes.parent,
                tables.GachaResultNodes.field, tables.GachaResultNodes.kind, tables.GachaResultNodes.value,
                order_by=(tables.GachaResultNodes.node,), draw_id=row[1]).fetchall())
        return row[0], result

    def record_draw(self, user_id, request_id, count, result):
        require_save(self.connection, user_id)
        rows = structured_values.flatten(result)
        cursor = self.connection.add(tables.GachaDraws(None, user_id, request_id, count))
        self.connection.add_all(
            tables.GachaResultNodes(cursor.lastrowid, *row) for row in rows)


def replace_entries(connection, key, rows, expected, shared):
    if advance(connection, key, expected) != 1:
        raise ValueError("卡池已被修改，请重新读取后再编辑")
    connection.remove(tables.DrawMembers, kind=key)
    connection.add_all(tables.DrawMembers(None, key, char, weight) for char, weight in rows)
    connection.execute(_close_empty(shared))
