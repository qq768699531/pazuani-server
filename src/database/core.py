import hashlib
import json
from contextlib import contextmanager

from .tables import PlayerSaves

TUTORIAL_CLEAR = 9


class StorageError(Exception):
    """Database failure without driver details in the protocol."""


class StorageConflict(StorageError):
    pass


def revision(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode("utf-8")).hexdigest()


def connect(path):
    return path.mysql.connection()


def require_save(connection, user_id):
    if not connection.exists(PlayerSaves, user_id=user_id):
        raise StorageConflict("player save not found")


@contextmanager
def transaction(path, operations=None, *, write=True):
    """一次借用对应一次事务。写入正常返回时提交，异常时整组回滚。"""
    with connect(path) as connection:
        connection.begin(write=write)
        with connection:
            yield connection if operations is None else operations(connection)
