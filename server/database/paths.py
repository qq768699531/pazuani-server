"""Explicit paths for the user and game-definition databases."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DatabasePaths:
    users: Path
    definitions: Path

    def __post_init__(self):
        users = Path(self.users).resolve()
        definitions = Path(self.definitions).resolve()
        if users == definitions:
            raise ValueError("user and definition databases must be separate")
        object.__setattr__(self, "users", users)
        object.__setattr__(self, "definitions", definitions)
