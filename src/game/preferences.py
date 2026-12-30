"""账号设置；初始关闭各选项，原服务默认值未确认。"""

from database import core, player_queries


FIELDS = player_queries.PREFERENCE_FIELDS
REMOTE_FIELDS = tuple(name for name in FIELDS if name.startswith("rem_"))


def with_defaults(values):
    return [0 if value is None else value for value in values]


def get(db, user_id):
    with core.read(db) as connection:
        row = player_queries.preferences(connection, user_id)
    if row is None:
        return None
    return dict(zip(FIELDS, with_defaults(row), strict=True))


def set_picture(db, user_id, value):
    with core.transaction(db) as connection:
        core.require_save(connection, user_id)
        player_queries.save_preferences(connection, user_id, {"awake_picture": value})


def set_remote(db, user_id, values):
    with core.transaction(db) as connection:
        core.require_save(connection, user_id)
        player_queries.save_preferences(connection, user_id, {name: values[name] for name in REMOTE_FIELDS})
