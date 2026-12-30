"""v63000 account removal. The seven-day withdrawal period is project policy."""

import logging
import time

from database import player
from database.core import StorageError, _sql, _write_transaction, connect


COOLING_MS = 7 * 24 * 60 * 60 * 1000


def now_ms():
    return time.time_ns() // 1_000_000


def deadline(db, user):
    row = db.execute(_sql("deletion_deadline"), (user,)).fetchone()
    return row[0] if row else None


def pending(path, user):
    with connect(path) as db:
        return deadline(db, user) is not None


def _withdraw(db, user, expected=None):
    due = deadline(db, user)
    if due is None or (expected is not None and due != expected) or now_ms() >= due:
        return False
    db.execute(_sql("deletion_remove"), (user, due))
    return True


def change(db, user, cancel):
    if not db.execute(_sql("_require_save_01"), (user,)).fetchone():
        return False
    if cancel:
        return _withdraw(db, user)
    due = deadline(db, user)
    now = now_ms()
    if due is not None and now >= due:
        return False
    if due is None:
        db.execute(_sql("deletion_schedule"), (user, now + COOLING_MS))
    return True


def withdraw(path, user, expected):
    if not isinstance(user, str) or not user or type(expected) is not int:
        raise ValueError("invalid withdrawal")
    with _write_transaction(path) as db:
        if not _withdraw(db, user, expected):
            raise ValueError("删号申请已变化或已到期，请刷新玩家资料")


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
                except StorageError:
                    logging.exception("Account deletion rolled back")
        except StorageError:
            logging.exception("Account deletion scan failed")
        stop.wait(60)
