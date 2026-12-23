import sqlite3
import os
import re
import tempfile
from pathlib import Path
from database.paths import DatabasePaths, MySQLDatabase
from contextlib import closing, contextmanager

USER_APPLICATION_ID = 1348093269
USER_SCHEMA_VERSION = 3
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


def _load_statements(filename="statements.sql"):
    statements = {}
    name = None
    lines = []
    for line in Path(__file__).with_name(filename).read_text(encoding="utf-8").splitlines():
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

_STATEMENTS = _load_statements()

def _sql(name):
    return _STATEMENTS[name]

def _validate_user_database(path):
    uri = Path(path).resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        if (connection.execute(_sql("user_application_id")).fetchone()[0] != USER_APPLICATION_ID
                or connection.execute(_sql("user_schema_version")).fetchone()[0] != USER_SCHEMA_VERSION):
            raise ValueError(f"unrecognized user database: {path}")

def initialize_user_database(path):
    path = Path(path)
    if path.exists():
        _validate_user_database(path)
        return
    fd, temporary = tempfile.mkstemp(prefix=".user-init-", suffix=".sqlite", dir=path.parent)
    os.close(fd)
    try:
        with closing(sqlite3.connect(temporary)) as connection:
            connection.execute(_sql("set_user_application_id"))
            connection.execute(_sql("set_user_schema_version"))
            connection.commit()
        _validate_user_database(temporary)
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass
        _validate_user_database(path)
    finally:
        Path(temporary).unlink(missing_ok=True)

def sqlite_diagnostic(error):
    """Expose SQLite's category and repository-defined CHECK constraints, not parameter values."""
    details = {}
    code = getattr(error, "sqlite_errorcode", None)
    name = getattr(error, "sqlite_errorname", None)
    if type(code) is int:
        details["code"] = code
    if isinstance(name, str) and re.fullmatch(r"SQLITE_[A-Z0-9_]+", name):
        details["name"] = name
    if name == "SQLITE_CONSTRAINT_CHECK":
        prefix = "CHECK constraint failed: "
        message = str(error)
        if message.startswith(prefix):
            constraint = message[len(prefix):]
            if (len(constraint) <= 256
                    and any(constraint in sql for sql in _STATEMENTS.values())):
                details["check"] = constraint
    return details

@contextmanager
def connect(path, *, isolation_level=""):
    if isinstance(path, MySQLDatabase):
        with path.mysql.connection() as connection:
            yield connection
        return
    if isinstance(path, DatabasePaths):
        users = path.users.resolve(strict=True).as_uri() + "?mode=rw"
        definitions = path.definitions.resolve(strict=True).as_uri() + "?mode=rw"
    else:
        users = path
        definitions = None
    with closing(sqlite3.connect(users, timeout=10, isolation_level=isolation_level, uri=True)) as connection:
        if definitions is not None:
            connection.execute(_sql("attach_definitions"), (definitions,))
        yield connection

def snapshot_reader(connection):
    """Read on the caller's transaction without expanding its update locks."""
    return connection.reader() if getattr(connection, "mysql", False) else connection


def shared_reader(connection):
    """Hold configuration stable until the surrounding grant commits."""
    return connection.reader(shared=True) if getattr(connection, "mysql", False) else connection


def _require_save(connection, user_id):
    if connection.execute(
        _sql("_require_save_01"), (user_id,)
    ).fetchone() is None:
        raise sqlite3.IntegrityError("player save not found")

@contextmanager
def _write_transaction(path, *, isolation_level=""):
    with connect(path, isolation_level=isolation_level) as connection:
        connection.execute(_sql("begin_write_transaction"))
        with connection:
            yield connection
