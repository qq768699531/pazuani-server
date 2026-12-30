from . import player_queries as queries
from .core import connect


def read_wallet_balance(path, user_id):
    with connect(path) as connection:
        return connection.execute(queries.balance(user_id)).fetchone()
