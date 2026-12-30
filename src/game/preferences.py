"""账号设置；初始关闭各选项，原服务默认值未确认。"""

from database import core, player_queries
from database.tables import PlayerPreferences

REMOTE_FIELDS = tuple(name for name in PlayerPreferences.columns() if name.startswith("rem_"))
FIELDS = ("awake_picture", *REMOTE_FIELDS)


def get(db, user_id):
    with core.connect(db) as connection:
        row = connection.execute(player_queries.preferences(user_id)).fetchone()
    if row is None:
        return None
    return dict(zip(FIELDS, row, strict=True))


def save(connection, user_id, changes):
    connection.sync(PlayerPreferences(user_id, **changes),
                    only=tuple(getattr(PlayerPreferences, name) for name in changes))


def set_picture(db, user_id, value):
    with core.transaction(db) as connection:
        core.require_save(connection, user_id)
        save(connection, user_id, {"awake_picture": value})


def set_remote(db, user_id, values):
    with core.transaction(db) as connection:
        core.require_save(connection, user_id)
        save(connection, user_id, {name: values[name] for name in REMOTE_FIELDS})
