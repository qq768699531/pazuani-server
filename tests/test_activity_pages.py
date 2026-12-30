"""6.3.0 HTML endpoints from MyPageArmyTop, RaidTop and event WebViews."""
import tempfile
import unittest
from unittest.mock import patch

from database import player
from web import account_handler
from game import challenge_battles
from tests import test_news_route
from tests.mysql_instance import test_db


class ActivityPages(unittest.TestCase):
    handler = test_news_route.NewsRouteTests.handler

    def page(self, name, db=None):
        h = self.handler("/~app03/HTML/" + name + ".php?token=private-query")
        h.server.db = db
        account_handler.AccountHandler.do_GET(h)
        h.send_response.assert_called_once_with(200)
        body = h.wfile.getvalue()
        headers = dict(c.args for c in h.send_header.call_args_list)
        self.assertEqual(headers["Content-Length"], str(len(body)))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertNotIn(b"private-query", body)
        self.assertIn("現行サーバー", body.decode())
        return body.decode()

    def test_activity_webviews(self):
        for name, expected in {
            "army/help": "合計覚醒値", "army/help_special": "次の対象",
            "army/reward": "100両", "army/reward_special": "100両", "army/story": "未公開",
            "quest/help": "扉", "ranking/help": "逃走", "ranking/absolute_reward": "順位報酬",
            "ranking/relative_reward": "50点", "ranking/ranking": "討伐点",
            "restaurant/help": "50,000,000両", "survival/help": "士気3",
            "toughEnemy/help": "2.5倍", "toughEnemy/reward": "16,000",
        }.items():
            with self.subTest(name=name):
                self.assertIn(expected, self.page(name))

    def test_config_and_markup(self):
        with patch.dict(challenge_battles.TOUGH, {1: ("<test>", 123, 4321)}):
            page = self.page("toughEnemy/reward")
            self.assertIn("&lt;test&gt;", page)
            self.assertIn("4,321", page)

    def test_live_rewards(self):
        with tempfile.TemporaryDirectory() as directory:
            db = test_db(directory)
            player.initialize_saves(db)
            page = self.page("survival/reward", db)
            for text in ("50両", "55両", "60両", "銅ダルマの鍵"):
                self.assertIn(text, page)
            self.assertIn("10点ごとに20両", self.page("quest/reward", db))
            from database.core import connect
            with connect(db) as conn, conn:
                conn.execute("INSERT INTO quest_map_override VALUES (1,'{}','{}')")
            h = self.handler("/~app03/HTML/quest/reward.php")
            h.server.db = db
            account_handler.AccountHandler.do_GET(h)
            self.assertEqual(h.respond.call_args.args[0], 503)

    def test_access_checked_before_rewards(self):
        for enabled, access, status in ((False, None, 404), (True, 403, 403)):
            h = self.handler("/~app03/HTML/survival/reward.php", enabled, access)
            account_handler.AccountHandler.do_GET(h)
            self.assertEqual(h.respond.call_args.args[0], status)
