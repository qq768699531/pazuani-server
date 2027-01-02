"""Mobage SDK account records. Device IDs do not authenticate players."""

import uuid

from database import accounts, core
from database.friends import Friends
from database.inventory import InventoryTransaction
from game.domain.numeric_rules import validate_display_name


# MyPageFriendSearchID displays the SDK string. GamePuzzle parses it as Int32.
# The nine-digit range is a server rule shared by both representations.
MIN_USER_ID = 100_000_000
MAX_USER_ID = 999_999_999


def is_user_id(value):
    return (isinstance(value, str) and len(value) == 9 and value.isascii() and value.isdecimal()
            and MIN_USER_ID <= int(value) <= MAX_USER_ID)


def _user_id(value):
    if not is_user_id(value):
        raise ValueError("invalid Mobage user ID")


def ensure_account(tx, user_id):
    if is_user_id(user_id):
        accounts.ensure_account(tx, int(user_id))


def initialize_name(tx, user_id, name):
    ensure_account(tx, user_id)
    tx.initialize_account_display_name(user_id, name)


def _identifier(value):
    if (not isinstance(value, str) or not value.strip() or len(value.encode("utf-8")) > 256
            or any(ord(char) < 32 for char in value)):
        raise ValueError("invalid Mobage identifier")


def _profile(tx, user_id, session_id):
    name = tx.account_display_name(user_id)
    validate_display_name(name)
    return {"user_id": user_id, "nickname": name, "session_id": session_id}


def login(db, device_id, default_display_name, user_id=None):
    """The first login may select an existing test account. Never modify saves."""
    _identifier(device_id)
    validate_display_name(default_display_name)
    with core.transaction(db, InventoryTransaction) as tx:
        current = tx.mobage_device(device_id)
        if current:
            if user_id is not None and user_id != current[0]:
                raise LookupError("device already bound")
            user_id = current[0]
        elif user_id is None:
            user_id = tx.create_mobage_account()
            if int(user_id) > MAX_USER_ID:
                # Roll back the allocation before any device or profile is bound.
                raise LookupError("Mobage user ID range exhausted")
        _user_id(user_id)
        session_id = uuid.uuid4().hex
        tx.mobage_login(device_id, user_id, session_id)
        initialize_name(tx, user_id, default_display_name)
        return _profile(tx, user_id, session_id)


def profile(db, device_id, session_id):
    _identifier(device_id)
    _identifier(session_id)
    with core.transaction(db, InventoryTransaction, write=False) as tx:
        current = tx.mobage_device(device_id)
        if not current or current[1] != session_id:
            raise LookupError("inactive Mobage session")
        return _profile(tx, current[0], session_id)


def rename(db, device_id, session_id, name):
    _identifier(device_id)
    _identifier(session_id)
    validate_display_name(name)
    with core.transaction(db, InventoryTransaction) as tx:
        current = tx.mobage_device(device_id)
        if not current or current[1] != session_id:
            raise ValueError("inactive Mobage session")
        return rename_player(tx, current[0], name)


def rename_player(tx, user_id, name):
    validate_display_name(name)
    if not tx.save_exists(user_id) or tx.set_account_name(user_id, name) != 1:
        raise ValueError("account unavailable")
    if tx.set_home_name(user_id, name) != 1:
        raise ValueError("home unavailable")
    return tx.account_display_name(user_id)


def logout(db, device_id, session_id):
    _identifier(device_id)
    _identifier(session_id)
    with core.transaction(db, InventoryTransaction) as tx:
        if not tx.mobage_logout(device_id, session_id):
            raise LookupError("inactive Mobage session")
    return {"status": "OK"}


def sessions(path, user):
    with core.read(path) as db:
        return accounts.active_sessions(db, user)


def profiles(path, user, keys):
    with core.transaction(path, Friends, write=False) as tx:
        if keys is None:
            keys = list(tx.friends(user))
        if not keys:
            return []
        names = {key: (account or home, bool(saved))
                 for key, account, home, saved in accounts.profiles(tx, sorted(set(keys)))
                 if account or home}
    # 请求中的顺序和重复项决定分页位置，批量查询只负责补全资料。
    return [(key, *names[key]) for key in keys if key in names]
