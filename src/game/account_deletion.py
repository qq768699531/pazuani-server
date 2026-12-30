"""v63000 account removal. The seven-day withdrawal period is project policy."""

import logging
import time

from database import core
from database import accounts, tables
from database.core import StorageError, connect


COOLING_MS = 7 * 24 * 60 * 60 * 1000


def now_ms():
    return time.time_ns() // 1_000_000


def deadline(db, user):
    row = db.get(tables.AccountDeletions, user_id=user)
    return row.deadline if row else None


def pending(path, user):
    with connect(path) as db:
        return deadline(db, user) is not None


def _withdraw(db, user, expected=None):
    due = deadline(db, user)
    if due is None or (expected is not None and due != expected) or now_ms() >= due:
        return False
    db.remove(tables.AccountDeletions, user_id=user, deadline=due)
    return True


def request(path, user, cancel, matches):
    # 校验和写入共用事务，避免注销后仍凭旧会话修改申请。
    with core.transaction(path) as db:
        if not any(matches(session) for session in accounts.active_sessions(db, user)):
            return False
        return change(db, user, cancel)


def change(db, user, cancel):
    if not db.exists(tables.PlayerSaves, user_id=user):
        return False
    if cancel:
        return _withdraw(db, user)
    due = deadline(db, user)
    now = now_ms()
    if due is not None and now >= due:
        return False
    if due is None:
        db.add(tables.AccountDeletions(user, now + COOLING_MS))
    return True


def withdraw(path, user, expected):
    if not isinstance(user, str) or not user or type(expected) is not int:
        raise ValueError("invalid withdrawal")
    with core.transaction(path) as db:
        if not _withdraw(db, user, expected):
            raise ValueError("删号申请已变化或已到期，请刷新玩家资料")


def expire(path, user):
    with core.transaction(path) as db:
        due = deadline(db, user)
        if due is None or now_ms() < due:
            return
        accounts.delete_save_rows(db, user)
        db.remove(tables.MobageDevices, user_id=user)
        db.remove(tables.AccountDisplayNames, user_id=user)
        db.remove(tables.MobageAccounts, user_id=int(user))
        db.remove(tables.AccountDeletions, user_id=user, deadline=due)


def expire_device(path, device):
    if not isinstance(device, str):
        raise ValueError("invalid device")
    with connect(path) as db:
        row = db.get(tables.MobageDevices, device_id=device)
        due = deadline(db, row.user_id) if row else None
    if due is not None and due <= now_ms():
        expire(path, row.user_id)


def sweep(path, stop):
    while not stop.is_set():
        try:
            with connect(path) as db:
                users = accounts.due_deletions(db, now_ms())
            for user in users:
                if stop.is_set():
                    return
                try:
                    expire(path, user)
                except StorageError:
                    logging.exception("Account deletion rolled back")
        except StorageError:
            logging.exception("Account deletion scan failed")
        stop.wait(60)
