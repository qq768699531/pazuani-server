from sqlalchemy import delete, false, func, select, update

from . import card_queries
from . import core, tables
from .activities import Activities
from .core import StorageConflict, require_save
from .tables import (
    ActivityProgress as Metric, CharacterFormationSlots as Slot, CharacterInstances as Card,
    PlayerItems as Item, PlayerWallets as Wallet, RestaurantState as State,
)


_MEAL_FIELDS = ("meal.day", "meal.decay_through", "meal.paid", "meal.leader", "meal.serial", "meal.inside")


def _leader(user):
    return (select(Slot.char_id, Slot.serial_no, func.coalesce(State.manpuku_rate, 0))
            .select_from(Slot).join(Card, card_queries.same_card(Card, Slot))
            .outerjoin(State, State.user_id == Slot.user_id).where(card_queries.leader(user)))


def clear_previous_leader(connection, user_id, char, serial, visit_fields):
    connection = core.session(connection)
    before = select(Slot.char_id).where(card_queries.leader(user_id))
    unchanged = before.where(Slot.char_id.is_not_distinct_from(char),
                             Slot.serial_no.is_not_distinct_from(serial)).exists()
    matching = unchanged if char is not None and serial is not None else false()
    connection.execute(update(State).where(
        State.user_id == user_id, ~unchanged).values(manpuku_rate=0))
    connection.execute(delete(Metric).where(
        Metric.user_id == user_id, Metric.metric.in_(visit_fields),
        ~matching))


class RestaurantTransaction(Activities):
    def meal_value(self, user, key):
        # 饭屋写请求已锁定本人存档。首次进店时锁读缺失的记录会让不同玩家
        # 同时锁住 activity_progress 的同一空隙，随后互相阻塞插入。
        return Activities(self.connection.reader()).value(user, key, -1)

    def state(self, user_id):
        return self.connection.fetch(
                   tables.RestaurantState, tables.RestaurantState.manpuku_rate,
                   tables.RestaurantState.last_home_at, tables.RestaurantState.last_exit_at,
                   tables.RestaurantState.realtime_countdown_end, user_id=user_id).fetchone()

    def edit_snapshot(self, user):
        state = self.state(user)
        if state is None:
            return None
        metrics = self.connection.execute(select(Metric.metric, Metric.value).where(
            Metric.user_id == user, Metric.metric.in_(_MEAL_FIELDS)).order_by(Metric.metric)).fetchall()
        return state, metrics

    def edit_state(self, user, rate, countdown):
        self.connection.change(
            tables.RestaurantState, dict(manpuku_rate=rate, realtime_countdown_end=int(countdown)), user_id=user)

    def restaurant_details(self, user_id):
        return self.connection.execute(_leader(user_id)).fetchone()

    def restaurant_fullness(self, user_id):
        return self.connection.execute(_leader(user_id).with_only_columns(func.coalesce(State.manpuku_rate, 0))).fetchone()

    def spend_money(self, user_id, amount):
        return self.connection.execute(update(Wallet).where(
            Wallet.user_id == user_id, Wallet.money >= amount).values(money=Wallet.money - amount)).rowcount

    def consume_item(self, user_id, item_id):
        return self.connection.execute(update(Item).where(
            Item.user_id == user_id, Item.item_id == item_id, Item.num >= 1).values(num=Item.num - 1)).rowcount

    def update_restaurant_fullness(self, user_id, rate):
        require_save(self.connection, user_id)
        if type(rate) not in (int, float) or not 0 <= rate <= 1:
            raise StorageConflict("invalid restaurant fullness")
        self.connection.sync(State(user_id, rate, None, None, 0), only=(State.manpuku_rate,))

    def record_restaurant_home(self, user_id, timestamp, countdown):
        require_save(self.connection, user_id)
        self.connection.sync(State(user_id, 0, timestamp, None, countdown),
                              only=(State.last_home_at, State.realtime_countdown_end))
        return self.connection.fetch(tables.RestaurantState, tables.RestaurantState.manpuku_rate, user_id=user_id).fetchone()[0]

    def record_restaurant_exit(self, user_id, timestamp):
        require_save(self.connection, user_id)
        self.connection.sync(State(user_id, 0, None, timestamp, 0), only=(State.last_exit_at,))
