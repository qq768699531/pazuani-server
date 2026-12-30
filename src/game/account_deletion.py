"""v63000 account removal. The seven-day withdrawal period is project policy."""

import logging
import time

from database import accounts, core, player_queries
from database.core import StorageError


COOLING_MS = 7 * 24 * 60 * 60 * 1000


def now_ms():
    return time.time_ns() // 1_000_000


def pending(path, user):
    with core.read(path) as db:
        return accounts.deadline(db, user) is not None


def _withdraw(db, user, expected=None):
    due = accounts.deadline(db, user)
    if due is None or (expected is not None and due != expected) or now_ms() >= due:
        return False
    accounts.clear_deletion(db, user, due)
    return True


def request(path, user, cancel, matches):
    # 校验和写入共用事务，避免注销后仍凭旧会话修改申请。
    with core.transaction(path) as db:
        if not any(matches(session) for session in accounts.active_sessions(db, user)):
            return False
        return change(db, user, cancel)


def change(db, user, cancel):
    if not player_queries.save_exists(db, user):
        return False
    if cancel:
        return _withdraw(db, user)
    due = accounts.deadline(db, user)
    now = now_ms()
    if due is not None and now >= due:
        return False
    if due is None:
        accounts.schedule_deletion(db, user, now + COOLING_MS)
    return True


def withdraw(path, user, expected):
    if not isinstance(user, str) or not user or type(expected) is not int:
        raise ValueError("invalid withdrawal")
    with core.transaction(path) as db:
        if not _withdraw(db, user, expected):
            raise ValueError("删号申请已变化或已到期，请刷新玩家资料")


def expire(path, user):
    with core.transaction(path) as db:
        due = accounts.deadline(db, user)
        if due is None or now_ms() < due:
            return
        accounts.delete_account(db, user, due)


def expire_device(path, device):
    if not isinstance(device, str):
        raise ValueError("invalid device")
    with core.read(path) as db:
        user = accounts.device_user(db, device)
        due = accounts.deadline(db, user) if user is not None else None
    if due is not None and due <= now_ms():
        expire(path, user)


def sweep(path, stop):
    while not stop.is_set():
        try:
            with core.read(path) as db:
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
