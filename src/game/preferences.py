"""账号设置；初始关闭各选项，原服务默认值未确认。"""

from database import core, player_queries
from database.tables import PlayerPreferences

REMOTE_FIELDS = tuple(name for name in PlayerPreferences.columns() if name.startswith("rem_"))


def get(db, user_id):
    with core.connect(db) as connection:
        row = connection.execute(player_queries.preferences(user_id)).fetchone()
    if row is None:
        return None
    return dict(zip(("awake_picture", *REMOTE_FIELDS), row, strict=True))


def set_picture(db, user_id, value):
    with core.transaction(db) as connection:
        core.require_save(connection, user_id)
        connection.sync(PlayerPreferences(user_id, awake_picture=value), only=(PlayerPreferences.awake_picture,))


def set_remote(db, user_id, values):
    changes = {name: values[name] for name in REMOTE_FIELDS}
    with core.transaction(db) as connection:
        core.require_save(connection, user_id)
        connection.sync(PlayerPreferences(user_id, **changes),
                        only=tuple(getattr(PlayerPreferences, name) for name in REMOTE_FIELDS))
