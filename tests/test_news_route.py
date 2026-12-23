import io
import unittest
from types import SimpleNamespace
from unittest import mock

from game import account_handler
from game import account_server


class NewsRouteTests(unittest.TestCase):
    def handler(self, path, enabled=True, access=None):
        return SimpleNamespace(
            path=path,
            server=SimpleNamespace(signed_protocol_enabled=enabled),
            game_access=mock.Mock(return_value=access),
            send_response=mock.Mock(),
            send_header=mock.Mock(),
            end_headers=mock.Mock(),
            respond=mock.Mock(),
            wfile=io.BytesIO(),
        )

    def test_news_and_unknown_route_use_same_handler(self):
        handler = self.handler("/news?id=17")
        account_handler.AccountHandler.do_GET(handler)
        handler.send_response.assert_called_once_with(200)
        self.assertIn("ローカル実装".encode(), handler.wfile.getvalue())
        handler.path = "/unknown"
        account_handler.AccountHandler.do_GET(handler)
        handler.respond.assert_called_once_with(404, {"error": "not found"})

    def test_news_retains_access_restrictions(self):
        for enabled, access, status in ((False, None, 404), (True, 403, 403)):
            handler = self.handler("/news", enabled, access)
            account_handler.AccountHandler.do_GET(handler)
            self.assertEqual(handler.respond.call_args.args[0], status)
            handler.send_response.assert_not_called()


if __name__ == "__main__":
    unittest.main()
