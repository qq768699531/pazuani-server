"""File-backed HTTP lifecycle fixture. Never loaded by the production launcher."""
from contextlib import contextmanager
from pathlib import Path

from game import launcher as main
from database import core, definitions
from database.paths import DatabasePaths, same_database


def endpoint(port, host="127.0.0.1", network="127.0.0.0/8"):
    from game.config import Endpoint
    import ipaddress
    return Endpoint((host, port), (f"http://{host}:{port}",), (ipaddress.IPv4Network(network),))


def run(runtime=None, port=53184, character_catalog_path=None, recovery_rules=None):
    @contextmanager
    def open_pair(directory, assets):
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

    settings = main.Settings(endpoint(port), ("127.0.0.1",))
    return main._run(runtime, settings, recovery_rules, open_pair)
