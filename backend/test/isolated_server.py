"""File-backed HTTP lifecycle fixture. Never loaded by the production launcher."""
from contextlib import contextmanager
from pathlib import Path

import main
from database import core, definitions
from database.paths import DatabasePaths, same_database


def run(runtime=None, port=main.SERVER_PORT, character_catalog_path=None, recovery_rules=None):
    @contextmanager
    def open_pair(directory):
        source = Path(character_catalog_path) if character_catalog_path is not None else directory / "definitions.sqlite"
        db = DatabasePaths(directory / "users.sqlite", source)
        for path in (db.users, db.definitions):
            if same_database(path, definitions.DEFAULT_PATH) or same_database(path, directory / "game.sqlite"):
                raise ValueError("legacy or template file cannot be used as a test database")
        if db.users.exists() != db.definitions.exists():
            raise ValueError("test database is missing")
        definitions.initialize(db.definitions)
        core.initialize_user_database(db.users)
        yield db

    return main._run(runtime, port, recovery_rules, open_pair)
