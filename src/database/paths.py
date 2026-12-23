"""MySQL connection pool and server paths."""
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .mysql_store import Pool


@dataclass(frozen=True)
class MySQLDatabase:
    mysql: "Pool"
    runtime: Path
    assets: Path
