"""MySQL HTTP lifecycle fixture. Never loaded by the production launcher."""
from contextlib import contextmanager
from pathlib import Path

from tests.mysql_instance import test_db
from game import launcher as main


def endpoint(port, host="127.0.0.1", network="127.0.0.0/8"):
    from game.config import Endpoint
    import ipaddress
    return Endpoint((host, port), (f"http://{host}:{port}",), (ipaddress.IPv4Network(network),))


def run(runtime=None, port=53184, recovery_rules=None):
    @contextmanager
    def open_pair(directory, assets):
        yield test_db(directory)

    settings = main.Settings(endpoint(port), ("127.0.0.1",))
    return main._run(runtime, settings, recovery_rules, open_pair)


if __name__ == "__main__":
    import json
    import sys
    from contextlib import closing
    from database.mysql_store import Pool
    from database.paths import MySQLDatabase

    @contextmanager
    def open_test_schema(directory, assets):
        options = json.load(sys.stdin)
        if options["host"] != "127.0.0.1" or not options["database"].startswith("isolated_"):
            raise ValueError("expected a disposable loopback test schema")
        with closing(Pool(**options)) as pool:
            pool.verify()
            yield MySQLDatabase(pool, directory, assets)

    port = int(sys.argv[2])
    main._run(Path(sys.argv[1]), main.Settings(endpoint(port), ("127.0.0.1",)), None, open_test_schema)
