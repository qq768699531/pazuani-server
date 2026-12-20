"""Mobage SDK test compatibility only. Device IDs do not authenticate players."""

import uuid

from database.inventory import inventory_transaction
from domain.numeric_rules import validate_display_name


# GamePuzzle.Update parses NetworkManager.m_UserID as Int32 before useStamina.
MAX_USER_ID = 2**31 - 1


def _user_id(value):
    if (not isinstance(value, str) or not value.isascii() or not value.isdecimal()
            or value.startswith("0") or len(value) > 10 or int(value) > MAX_USER_ID):
        raise ValueError("invalid Mobage user ID")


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
    with inventory_transaction(db, write=True) as tx:
        current = tx.mobage_device(device_id)
        if current:
            if user_id is not None and user_id != current[0]:
                raise LookupError("device already bound")
            user_id = current[0]
        elif user_id is None:
            user_id = tx.create_mobage_account()
        _user_id(user_id)
        session_id = uuid.uuid4().hex
        tx.mobage_login(device_id, user_id, session_id)
        tx.initialize_account_display_name(user_id, default_display_name)
        result = _profile(tx, user_id, session_id)
        tx.commit()
        return result


def profile(db, device_id, session_id):
    _identifier(device_id)
    _identifier(session_id)
    with inventory_transaction(db, snapshot=True) as tx:
        current = tx.mobage_device(device_id)
        if not current or current[1] != session_id:
            raise LookupError("inactive Mobage session")
        return _profile(tx, current[0], session_id)


def logout(db, device_id, session_id):
    _identifier(device_id)
    _identifier(session_id)
    with inventory_transaction(db, write=True) as tx:
        if not tx.mobage_logout(device_id, session_id):
            raise LookupError("inactive Mobage session")
        tx.commit()
    return {"status": "OK"}
