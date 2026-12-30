"""Check published 6.3.0 coverage against the dispatcher, not just known names."""
from pathlib import Path
import csv
import unittest

from tools.audit_client_routes import REQUEST_PATHS
from client import service, signed_dispatch, simulated_catalog


class InterfaceIndex(unittest.TestCase):
    def test_player_routes_and_closed_actions_are_disjoint_and_exhaustive(self):
        get = {service.VERSION_PATH, service.TEMPORARY_CREDENTIAL_PATH}
        closed = {"/~app03/v63000/request_debug_cache_delete.php",
                  "/~app03/v63000/request_stock_add.php"}
        self.assertEqual(closed, {f"/~app03/v63000/{action}.php" for action in simulated_catalog.INACTIVE})
        self.assertEqual(signed_dispatch.OPEN_PATHS, service.IMPLEMENTED_POST_PATHS - closed)
        self.assertEqual(REQUEST_PATHS, get | service.IMPLEMENTED_POST_PATHS)
        self.assertEqual(set(service.SIGNED_OWNERS), service.IMPLEMENTED_POST_PATHS)
        self.assertEqual((len(REQUEST_PATHS), len(signed_dispatch.OPEN_PATHS)), (189, 185))

    def test_client_requests_match_dispatch_and_access_policy(self):
        # 独立的客户端清单能发现服务端同时漏掉路由和处理器的情况。
        source = Path(__file__).resolve().parents[1] / "docs/evidence/android_63000.csv"
        with source.open(encoding="utf8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        paths = {"/~app03/v63000/" + row["endpoint"]: row["method"] for row in rows}
        self.assertEqual(len(paths), len(rows))
        self.assertEqual(paths.keys(), REQUEST_PATHS)
        for path, method in paths.items():
            self.assertEqual(method, "POST" if path in service.IMPLEMENTED_POST_PATHS else "GET", path)

        reviewed = [row for row in rows if row["review_id"]]
        self.assertEqual(sorted(int(row["review_id"]) for row in reviewed), list(range(1, 152)))
        closed = {35: "request_stock_add.php", 151: "request_debug_cache_delete.php"}
        for row in reviewed:
            number = int(row["review_id"])
            if number in closed:
                self.assertEqual(row["endpoint"], closed[number])
            path = "/~app03/v63000/" + row["endpoint"]
            self.assertEqual(path in signed_dispatch.OPEN_PATHS, number not in closed, path)
