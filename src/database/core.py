import hashlib
import json
from pathlib import Path
from contextlib import contextmanager

TUTORIAL_CLEAR = 9


class StorageError(Exception):
    """Database failure without driver details in the protocol."""


class StorageConflict(StorageError):
    pass


class Statement(str):
    """Keep the SQL identifier when passed through a DB-API compatible connection."""
    def __new__(cls, name, text):
        instance = super().__new__(cls, text)
        instance.name = name
        return instance


def revision(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode("utf-8")).hexdigest()


def load_statements(path):
    statements = {}
    name = None
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("-- name: "):
            if name is not None:
                statements[name] = "\n".join(lines).strip()
            name = line.removeprefix("-- name: ").strip()
            if not name or name in statements:
                raise ValueError("invalid or duplicate database statement name")
            lines = []
        elif name is None:
            if line.strip():
                raise ValueError("database statement file must start with a name")
        else:
            lines.append(line)
    if name is not None:
        statements[name] = "\n".join(lines).strip()
    if not statements or any(not statement for statement in statements.values()):
        raise ValueError("database statement file is empty or incomplete")
    return {key: Statement(key, text) for key, text in statements.items()}

_STATEMENTS = load_statements(Path(__file__).with_name("statements.sql"))

def _sql(name):
    return _STATEMENTS[name]

@contextmanager
def connect(path):
    with path.mysql.connection() as connection:
        yield connection


def snapshot_reader(connection):
    """Read on the caller's transaction without expanding its update locks."""
    return connection.reader()


def shared_reader(connection):
    """Hold configuration stable until the surrounding grant commits."""
    return connection.reader(shared=True)


def _require_save(connection, user_id):
    if connection.execute(
        _sql("_require_save_01"), (user_id,)
    ).fetchone() is None:
        raise StorageConflict("player save not found")

@contextmanager
def _write_transaction(path):
    with connect(path) as connection:
        connection.execute(_sql("begin_write_transaction"))
        with connection:
            yield connection
