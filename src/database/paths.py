"""Production database and isolated file pairs for tests and offline tools."""

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .mysql_store import Pool


def same_database(left, right):
    left, right = Path(left).resolve(), Path(right).resolve()
    return left == right or (left.exists() and right.exists() and left.samefile(right))


@dataclass(frozen=True)
class DatabasePaths:
    users: Path
    definitions: Path

    def __post_init__(self):
        users = Path(self.users).resolve()
        definitions = Path(self.definitions).resolve()
        if same_database(users, definitions):
            raise ValueError("user and definition databases must be separate")
        object.__setattr__(self, "users", users)
        object.__setattr__(self, "definitions", definitions)


@dataclass(frozen=True)
class MySQLDatabase:
    mysql: "Pool"
    runtime: Path
    assets: Path
