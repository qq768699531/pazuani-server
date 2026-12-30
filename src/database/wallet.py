from .core import _sql, connect

def read_wallet_balance(path, user_id):
    with connect(path) as connection:
        return connection.execute(
            _sql("read_wallet_balance_01"), (user_id,)
        ).fetchone()
