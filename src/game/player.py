"""玩家存档查询与剧情记录。缺少存档和空库存是不同的结果。"""

from database import core, player_queries as queries, tables
from database.core import connect


def is_tutorial_complete(db, user_id):
    with connect(db) as connection:
        return connection.exists(tables.TutorialCompleted, user_id=user_id)


def tutorial_character(db, user_id):
    with connect(db) as connection:
        row = connection.execute(queries.character(user_id, pending=True)).fetchone()
    return row[0] if row else None


def supported_character(db, user_id):
    with connect(db) as connection:
        return supported_character_in_transaction(connection, user_id)


def supported_character_in_transaction(connection, user_id):
    row = connection.execute(queries.character(user_id)).fetchone()
    return row[0] if row else None


def starter_selection(db, user_id):
    with connect(db) as connection:
        row = connection.fetch(tables.StarterSelections, tables.StarterSelections.selection, user_id=user_id).fetchone()
    return None if row is None else row[0]


def items(db, user_id):
    with connect(db) as connection:
        rows = connection.execute(queries.items(user_id)).fetchall()
    if not rows:
        return None
    return [row for row in rows if row[0] is not None]


def played_story_events(db, user_id):
    with connect(db) as connection:
        return list(connection.fetch(
                        tables.StoryPlayed, tables.StoryPlayed.adv_part_id, tables.StoryPlayed.event_type,
                        order_by=(tables.StoryPlayed.event_type,), user_id=user_id))


def item_parameters(db, user_id, item_id):
    with connect(db) as connection:
        return connection.execute(queries.item_parameters(user_id, item_id)).fetchone()


def incoming_friend_request_count(db, user_id):
    with connect(db) as connection:
        row = connection.execute(queries.incoming(user_id)).fetchone()
    return row[0] if row is not None else None


def unopened_mail_count(db, user_id):
    with connect(db) as connection:
        row = connection.execute(queries.unread(user_id)).fetchone()
    return row[0] if row is not None else None


def record_story_played(db, user_id, adv_part_id, event_type):
    with core.transaction(db) as connection:
        if supported_character_in_transaction(connection, user_id) is None:
            return False
        connection.add(tables.StoryPlayed(user_id, adv_part_id, event_type), ignore=True)
        return True


def save_exists(db, user_id):
    with connect(db) as connection:
        return connection.exists(tables.PlayerSaves, user_id=user_id)


def validate_user_id(user_id):
    if (not isinstance(user_id, str) or not user_id or len(user_id.encode("utf-8")) > 256
            or any(ord(char) < 32 or ord(char) == 127 for char in user_id)):
        raise ValueError("invalid player id")
    return user_id


def require_player(db, user_id):
    if not db.exists(tables.PlayerSaves, user_id=user_id):
        raise LookupError("player not found")
