from contextlib import contextmanager

from . import tables
from .core import StorageConflict, _require_save, _sql, connect, snapshot_reader
from .activities import Activities

class RestaurantTransaction(Activities):
    def meal_value(self, user, key):
        # 饭屋写请求已锁定本人存档。首次进店时锁读缺失的记录会让不同玩家
        # 同时锁住 activity_progress 的同一空隙，随后互相阻塞插入。
        return Activities(snapshot_reader(self._connection)).value(user, key, -1)

    def state(self, user_id):
        return self._connection.fetch(
                   tables.RestaurantState, tables.RestaurantState.manpuku_rate,
                   tables.RestaurantState.last_home_at, tables.RestaurantState.last_exit_at,
                   tables.RestaurantState.realtime_countdown_end, user_id=user_id).fetchone()

    def edit_snapshot(self, user):
        state = self.state(user)
        if state is None:
            return None
        metrics = self._connection.execute(_sql("restaurant_edit_metrics"), (user,)).fetchall()
        return state, metrics

    def edit_state(self, user, rate, countdown):
        self._connection.change(
            tables.RestaurantState, dict(manpuku_rate=rate, realtime_countdown_end=int(countdown)), user_id=user)

    def restaurant_details(self, user_id):
        return self._connection.execute(
            _sql("restauranttransaction_restaurant_details_01"), (user_id,),
        ).fetchone()

    def restaurant_fullness(self, user_id):
        return self._connection.execute(
            _sql("restauranttransaction_restaurant_fullness_01"), (user_id,),
        ).fetchone()

    def spend_money(self, user_id, amount):
        return self._connection.execute(
            _sql("restauranttransaction_spend_money_01"),
            (amount, user_id, amount),
        ).rowcount

    def consume_item(self, user_id, item_id):
        return self._connection.execute(
            _sql("restauranttransaction_consume_item_01"), (user_id, item_id),
        ).rowcount

    def update_restaurant_fullness(self, user_id, rate):
        _require_save(self._connection, user_id)
        if type(rate) not in (int, float) or not 0 <= rate <= 1:
            raise StorageConflict("invalid restaurant fullness")
        self._connection.execute(
            _sql("restauranttransaction_update_restaurant_fullness_01"),
            (user_id, rate),
        )

    def record_restaurant_home(self, user_id, timestamp, countdown):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("restauranttransaction_record_restaurant_home_01"),
            (user_id, timestamp, countdown),
        )
        return self._connection.fetch(tables.RestaurantState, tables.RestaurantState.manpuku_rate, user_id=user_id).fetchone()[0]

    def record_restaurant_exit(self, user_id, timestamp):
        _require_save(self._connection, user_id)
        self._connection.execute(
            _sql("restauranttransaction_record_restaurant_exit_01"),
            (user_id, timestamp),
        )

@contextmanager
def restaurant_transaction(path, *, write=False):
    with connect(path) as connection:
        connection.execute(_sql("begin_write_transaction") if write else _sql("inventory_transaction_01"))
        with connection:
            yield RestaurantTransaction(connection)
