import hashlib
import json
from contextlib import contextmanager

from .tables import PlayerSaves


class StorageError(Exception):
    """Database failure without driver details in the protocol."""


class StorageConflict(StorageError):
    pass


def revision(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode("utf-8")).hexdigest()


class Operations:
    def __init__(self, connection):
        self.connection = session(connection)

    def read_only(self):
        """沿用当前事务的快照，查询其他玩家时不扩大写锁范围。"""
        return type(self)(self.connection.reader())


def session(source):
    """跨模块的读写使用调用方已持有的会话，保留快照与锁级别。"""
    return source.connection if isinstance(source, Operations) else source


def connect(path):
    return path.mysql.connection()


@contextmanager
def read(path, operations=None):
    """同一只读快照中复用连接，禁止意外写入。"""
    with connect(path) as connection:
        reader = connection.reader()
        yield reader if operations is None else operations(reader)


def require_save(connection, user_id):
    if not session(connection).exists(PlayerSaves, user_id=user_id):
        raise StorageConflict("player save not found")


@contextmanager
def transaction(path, operations=None, *, write=True):
    """一次借用对应一次事务。写入正常返回时提交，异常时整组回滚。"""
    with connect(path) as connection:
        connection.begin(write=write)
        with connection:
            yield connection if operations is None else operations(connection)
