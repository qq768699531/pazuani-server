from . import player_queries as queries
from .core import _require_save, _write_transaction, connect
from .tables import PlayerPreferences


def read_preferences(path, user_id):
    with connect(path) as connection:
        return connection.execute(queries.preferences(user_id)).fetchone()


def update_picture_preference(path, user_id, value):
    with _write_transaction(path) as connection:
        _require_save(connection, user_id)
        connection.sync(PlayerPreferences(user_id, awake_picture=value), only=(PlayerPreferences.awake_picture,))


def update_remote_preferences(path, user_id, values):
    p = PlayerPreferences
    flags = (p.rem_gacha, p.rem_gacha_10, p.rem_gacha_boss, p.rem_battle, p.rem_friend, p.rem_help, p.rem_evo)
    with _write_transaction(path) as connection:
        _require_save(connection, user_id)
        changes = {field.key: value for field, value in zip(flags, values, strict=True)}
        connection.sync(p(user_id, **changes), only=flags)
