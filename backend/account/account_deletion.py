"""v63000 account removal. The seven-day withdrawal period is project policy."""

import hmac
import logging
import sqlite3
from database.core import StorageError
import time

from database import player
from database.core import _sql, _write_transaction, connect


COOLING_MS = 7 * 24 * 60 * 60 * 1000


def now_ms():
    return time.time_ns() // 1_000_000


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


def deadline(db, user):
    row = db.execute(_sql("deletion_deadline"), (user,)).fetchone()
    return row[0] if row else None


def pending(path, user):
    with connect(path) as db:
        return deadline(db, user) is not None


def change(path, user, payload, cancel):
    with _write_transaction(path) as db:
        if not any(hmac.compare_digest(_game_session(session, payload["device_id"]).encode(),
                                       payload["session_id"].encode())
                   for (session,) in _sessions(db, user)):
            return False
        if not db.execute(_sql("_require_save_01"), (user,)).fetchone():
            return False
        due = deadline(db, user)
        now = now_ms()
        if due is not None and now >= due:
            return False
        if cancel:
            if due is None:
                return False
            db.execute(_sql("deletion_remove"), (user, due))
        elif due is None:
            db.execute(_sql("deletion_schedule"), (user, now + COOLING_MS))
        return True


def withdraw(path, user, expected):
    if not isinstance(user, str) or not user or type(expected) is not int:
        raise ValueError("invalid withdrawal")
    with _write_transaction(path) as db:
        if deadline(db, user) != expected or now_ms() >= expected:
            raise ValueError("删号申请已变化或已到期，请刷新玩家资料")
        db.execute(_sql("deletion_remove"), (user, expected))


def expire(path, user):
    with _write_transaction(path) as db:
        due = deadline(db, user)
        if due is None or now_ms() < due:
            return
        player.delete_save_rows(db, user)
        db.execute(_sql("erase_devices"), (user,))
        db.execute(_sql("erase_name"), (user,))
        db.execute(_sql("erase_account"), (int(user),))
        db.execute(_sql("deletion_remove"), (user, due))


def expire_device(path, device):
    if not isinstance(device, str):
        raise ValueError("invalid device")
    with connect(path) as db:
        row = db.execute(_sql("mobage_device"), (device,)).fetchone()
        due = deadline(db, row[0]) if row else None
    if due is not None and due <= now_ms():
        expire(path, row[0])


def sweep(path, stop):
    while not stop.is_set():
        try:
            with connect(path) as db:
                rows = db.execute(_sql("deletion_due"), (now_ms(),)).fetchall()
            for (user,) in rows:
                if stop.is_set():
                    return
                try:
                    expire(path, user)
                except (sqlite3.Error, StorageError):
                    logging.exception("Account deletion rolled back")
        except (sqlite3.Error, StorageError):
            logging.exception("Account deletion scan failed")
        stop.wait(60)
