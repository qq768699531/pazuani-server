"""Check published 6.3.0 coverage against the dispatcher, not just known names."""
from pathlib import Path
import re
import unittest

from game import service, signed_dispatch, simulated_catalog


class InterfaceIndex(unittest.TestCase):
    docs = Path(__file__).resolve().parents[1] / "docs"

    def test_player_routes_and_closed_actions_are_disjoint_and_exhaustive(self):
        get = {service.VERSION_PATH, service.TEMPORARY_CREDENTIAL_PATH}
        closed = {"/~app03/v63000/request_debug_cache_delete.php",
                  "/~app03/v63000/request_stock_add.php"}
        self.assertEqual(closed, {f"/~app03/v63000/{action}.php" for action in simulated_catalog.INACTIVE})
        self.assertEqual(signed_dispatch.OPEN_PATHS, service.IMPLEMENTED_POST_PATHS - closed)
        self.assertEqual(service.REQUEST_PATHS, get | service.IMPLEMENTED_POST_PATHS)
        self.assertEqual(set(service.SIGNED_OWNERS), service.IMPLEMENTED_POST_PATHS)
        self.assertEqual((len(service.REQUEST_PATHS), len(signed_dispatch.OPEN_PATHS)), (189, 185))

    def test_route_reference_and_acceptance_matrix_match_runtime_policy(self):
        doc = (self.docs / "V63000_ROUTES.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\| (GET|POST) \| `(\w+\.php)` \| ([^ |]+)", doc, re.M)
        indexed = {"/~app03/v63000/" + file: (method, state) for method, file, state in rows}
        self.assertEqual(len(indexed), len(rows))
        self.assertEqual(set(indexed), set(service.REQUEST_PATHS))
        for path, (method, state) in indexed.items():
            if path not in service.IMPLEMENTED_POST_PATHS:
                self.assertEqual((method, state), ("GET", "原有路由"))
            else:
                expected = "已开放" if path in signed_dispatch.OPEN_PATHS else "关闭"
                self.assertEqual((method, state), ("POST", expected), path)
        doc = (self.docs / "V63000_TDD.md").read_text(encoding="utf-8")
        actions = re.findall(r"^\| (\d{3}) \| (开放|关闭) `(\w+\.php)`", doc, re.M)
        self.assertEqual(sorted(int(key) for key, *_ in actions), list(range(1, 152)))
        self.assertEqual(len({file for _, _, file in actions}), len(actions))
        for _, state, file in actions:
            path = "/~app03/v63000/" + file
            self.assertEqual(state, indexed[path][1].removeprefix("已"), file)
