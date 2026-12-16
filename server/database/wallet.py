from .core import _sql, connect

def initialize_wallets(path):
    with connect(path) as connection:
        connection.execute(_sql("begin_write_transaction"))
        connection.execute(
            _sql("initialize_wallets_01")
        )
        connection.commit()

def read_wallet_balance(path, user_id):
    with connect(path) as connection:
        return connection.execute(
            _sql("read_wallet_balance_01"), (user_id,)
        ).fetchone()
