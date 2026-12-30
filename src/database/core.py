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


def _require_save(connection, user_id):
    if not connection.exists(PlayerSaves, user_id=user_id):
        raise StorageConflict("player save not found")


@contextmanager
def _write_transaction(path):
    with connect(path) as connection:
        connection.begin(write=True)
        with connection:
            yield connection
