from .core import _require_save, _sql, connect

def initialize_preferences(path):
    with connect(path) as connection:
        connection.execute(
            _sql("initialize_preferences_01")
        )
        connection.commit()

def read_preferences(path, user_id):
    with connect(path) as connection:
        return connection.execute(
            _sql("read_preferences_01"), (user_id,)
        ).fetchone()

def update_picture_preference(path, user_id, value):
    with connect(path) as connection:
        connection.execute(_sql("begin_write_transaction"))
        _require_save(connection, user_id)
        connection.execute(
            _sql("update_picture_preference_01"),
            (user_id, value),
        )
        connection.commit()

def update_remote_preferences(path, user_id, values):
    with connect(path) as connection:
        connection.execute(_sql("begin_write_transaction"))
        _require_save(connection, user_id)
        connection.execute(
            _sql("update_remote_preferences_01"),
            (user_id, *values),
        )
        connection.commit()
