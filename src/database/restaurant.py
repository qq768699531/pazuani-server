from sqlalchemy import delete, func, select, update

from . import card_queries
from . import core, tables
from .activities import Activities
from .core import require_save
from .tables import (
    ActivityProgress as Metric, CharacterFormationSlots as Slot, CharacterInstances as Card,
    PlayerWallets as Wallet, RestaurantState as State,
)


def _leader(user, slot):
    return (select(Slot.char_id, Slot.serial_no, func.coalesce(State.manpuku_rate, 0))
            .select_from(Slot).join(Card, card_queries.same_card(Card, Slot))
            .outerjoin(State, State.user_id == Slot.user_id).where(card_queries.formation_slot(user, *slot)))


def formation_slot(tx, user, table, position):
    return core.session(tx).fetch(Slot, Slot.char_id, Slot.serial_no, user_id=user, tbl_id=table,
                                  position=position).fetchone()


def clear_metrics(tx, user, fields):
    core.session(tx).execute(delete(Metric).where(Metric.user_id == user, Metric.metric.in_(fields)))


def set_fullness(tx, user, rate):
    core.session(tx).change(State, dict(manpuku_rate=rate), user_id=user)


class RestaurantTransaction(Activities):
    def state(self, user_id):
        return self.connection.fetch(
                   tables.RestaurantState, tables.RestaurantState.manpuku_rate,
                   tables.RestaurantState.last_home_at, tables.RestaurantState.last_exit_at,
                   tables.RestaurantState.realtime_countdown_end, user_id=user_id).fetchone()

    def edit_snapshot(self, user, fields):
        state = self.state(user)
        if state is None:
            return None
        metrics = self.connection.execute(select(Metric.metric, Metric.value).where(
            Metric.user_id == user, Metric.metric.in_(fields)).order_by(Metric.metric)).fetchall()
        return state, metrics

    def edit_state(self, user, rate, countdown):
        self.connection.change(
            tables.RestaurantState, dict(manpuku_rate=rate, realtime_countdown_end=int(countdown)), user_id=user)

    def restaurant_details(self, user_id, slot):
        return self.connection.execute(_leader(user_id, slot)).fetchone()

    def restaurant_fullness(self, user_id, slot):
        return self.connection.execute(_leader(user_id, slot).with_only_columns(func.coalesce(State.manpuku_rate, 0))).fetchone()

    def spend_money(self, user_id, amount):
        return self.connection.execute(update(Wallet).where(
            Wallet.user_id == user_id, Wallet.money >= amount).values(money=Wallet.money - amount)).rowcount

    def update_restaurant_fullness(self, user_id, rate):
        require_save(self.connection, user_id)
        self.connection.sync(State(user_id, rate, None, None, 0), only=(State.manpuku_rate,))

    def record_restaurant_home(self, user_id, timestamp, countdown):
        require_save(self.connection, user_id)
        self.connection.sync(State(user_id, 0, timestamp, None, countdown),
                              only=(State.last_home_at, State.realtime_countdown_end))
        return self.connection.fetch(tables.RestaurantState, tables.RestaurantState.manpuku_rate, user_id=user_id).fetchone()[0]

    def record_restaurant_exit(self, user_id, timestamp):
        require_save(self.connection, user_id)
        self.connection.sync(State(user_id, 0, None, timestamp, 0), only=(State.last_exit_at,))
