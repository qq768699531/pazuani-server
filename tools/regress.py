"""Run selected pazuani-server unittest cases once, with the repository test environment."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


def run(suite, *, stream=None):
    return unittest.TextTestRunner(stream=stream, verbosity=2, failfast=True).run(suite)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="List unique test IDs without running them")
    mode.add_argument("--final", action="store_true", help="Compile the server before regression")
    parser.add_argument("targets", nargs="+", help="Dotted tests.test_* modules, classes or methods")
    args = parser.parse_args()
    if not all(t.startswith("tests.test_") and all(part.isidentifier() for part in t.split("."))
               for t in args.targets):
        parser.error("Use dotted tests.test_* names")
    root = Path.cwd()
    if not (root / "tests/mysql_instance.py").is_file() or not (root / "src/game").is_dir():
        parser.error("Run from the pazuani-server repository root")
    paths = [str(root / "src"), str(root)]
    sys.path[:0] = paths
    os.environ["PYTHONPATH"] = os.pathsep.join(paths + list(filter(None, os.environ.get("PYTHONPATH", "").split(os.pathsep))))
    if not os.environ.get("PAZUANI_TEST_MYSQLD") and not shutil.which("mysqld"):
        if shutil.which("git"):
            config = subprocess.run(["git", "config", "--local", "--path", "--get", "pazuani.mysqld"],
                                    capture_output=True, encoding="utf-8")
            if config.returncode == 0:
                os.environ["PAZUANI_TEST_MYSQLD"] = config.stdout.strip()
    if args.final:
        result = subprocess.run([sys.executable, "-m", "compileall", "-q", "src"])
        if result.returncode:
            return result.returncode
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromNames(list(dict.fromkeys(args.targets)))
    if loader.errors:
        parser.error("\n".join(loader.errors))
    selected = {case.id(): case for case in cases(suite)}
    if not selected:
        parser.error("No tests selected")
    if args.list:
        print(*selected, sep="\n")
        return 0
    from tests.mysql_instance import close_shared
    try:
        result = run(unittest.TestSuite(selected.values()))
    finally:
        close_shared()
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    sys.exit(main())
