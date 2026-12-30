"""Bind SDK credentials to the device that sent the game request."""

import hmac

from database.core import _sql, _write_transaction, connect
from game import account_deletion


def verifier(session):
    return hmac.digest(session.encode(), b"AuthorizeToken", "sha256").hex()


def _game_session(session, device):
    return hmac.digest(session.encode(), b"game:" + device.encode(), "sha256").hex()


def _sessions(db, user):
    return db.execute(_sql("active_sdk_sessions"), (user,)).fetchall()


def exchange(path, payload):
    # SDK and Unity device identifiers differ. Bind the game session to both
    # the live SDK login and the device sent by NetworkManager.SendVerifier.
    with connect(path) as db:
        for (session,) in _sessions(db, payload["user_id"]):
            if hmac.compare_digest(verifier(session).encode(), payload["verifier"].encode()):
                return _game_session(session, payload["device_id"])
    raise ValueError("invalid verifier")


def change_deletion(path, user, payload, cancel):
    # 校验和写入共用事务，避免注销后仍凭旧会话修改申请。
    with _write_transaction(path) as db:
        if not any(hmac.compare_digest(_game_session(session, payload["device_id"]).encode(),
                                       payload["session_id"].encode())
                   for (session,) in _sessions(db, user)):
            return False
        return account_deletion.change(db, user, cancel)
