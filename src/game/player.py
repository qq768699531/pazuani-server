"""玩家存档查询与剧情记录。缺少存档和空库存是不同的结果。"""

from database import core, gift_store, player_queries as queries


def is_tutorial_complete(db, user_id):
    with core.read(db) as connection:
        return queries.tutorial_completed(connection, user_id)


def tutorial_character(db, user_id):
    with core.read(db) as connection:
        row = queries.character_state(connection, user_id)
        return row[0] if row and row[1] else None


def supported_in_transaction(tx, user_id):
    row = queries.character_state(tx, user_id)
    return row[0] if row and (row[1] or row[2]) else None


def supported_character(db, user_id):
    with core.read(db) as connection:
        return supported_in_transaction(connection, user_id)


def starter_selection(db, user_id):
    with core.read(db) as connection:
        return queries.starter_selection(connection, user_id)


def usable_item_count(tx, user, item):
    held = gift_store.item_balance(tx, user, item)
    return held[0] if held and held[1] == item else 0


def consume_item(tx, user, item, count):
    if not tx.decrement_item(user, item, count):
        raise LookupError("missing item")
    held = gift_store.item_balance(tx, user, item)
    if held is None:
        raise LookupError("missing item")
    return held[1]


def items(db, user_id):
    with core.read(db) as connection:
        rows = queries.items(connection, user_id)
    if not rows:
        return None
    return [row for row in rows if row[0] is not None]


def played_story_events(db, user_id):
    with core.read(db) as connection:
        return queries.played_story_events(connection, user_id)


def item_parameters(db, user_id, item_id):
    with core.read(db) as connection:
        return queries.item_parameters(connection, user_id, item_id)


def incoming_friend_request_count(db, user_id):
    with core.read(db) as connection:
        return queries.incoming(connection, user_id)


def unopened_mail_count(db, user_id):
    with core.read(db) as connection:
        return queries.unread(connection, user_id)


def record_story_played(db, user_id, adv_part_id, event_type):
    with core.transaction(db) as connection:
        if supported_in_transaction(connection, user_id) is None:
            return False
        queries.record_story(connection, user_id, adv_part_id, event_type)
        return True


def save_exists(db, user_id):
    with core.read(db) as connection:
        return queries.save_exists(connection, user_id)


def validate_user_id(user_id):
    if (not isinstance(user_id, str) or not user_id or len(user_id.encode("utf-8")) > 256
            or any(ord(char) < 32 or ord(char) == 127 for char in user_id)):
        raise ValueError("invalid player id")
    return user_id


def require_player(db, user_id):
    if not queries.save_exists(db, user_id):
        raise LookupError("player not found")
