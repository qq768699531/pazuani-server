"""Android 6.3.0 MyPageSugorokuTop CButtonHelp / CButtonReward WebViews."""
import tempfile
import unittest

from game import item_definitions as admin_items
from web import account_handler
from tests import test_news_route
from tests.mysql_instance import test_db


class SugorokuPages(unittest.TestCase):
    handler = test_news_route.NewsRouteTests.handler

    def page(self, name, db=None):
        h = self.handler(f"/~app03/HTML/sugoroku/{name}.php?token=hidden-value")
        h.server.db = db
        account_handler.AccountHandler.do_GET(h)
        h.send_response.assert_called_once_with(200)
        body = h.wfile.getvalue()
        headers = dict(call.args for call in h.send_header.call_args_list)
        self.assertEqual(headers["Content-Length"], str(len(body)))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertNotIn(b"hidden-value", body)
        self.assertIn("現行サーバー", body.decode())
        return body.decode()

    def test_help_identifies_the_player_piece_and_free_roll(self):
        body = self.page("help")
        for text in ("スタートから6歩目", "限定武将1体", "自分のコマ", "闘志", "49マス", "あに玉50個", "3マス進む", "1～6", "もう一度", "20両", "60両", "金たぬき", "銅ダルマの鍵", "召集令状"):
            self.assertIn(text, body)

    def test_rewards_show_live_key_names_without_rendering_their_markup(self):
        with tempfile.TemporaryDirectory() as directory:
            db = test_db(directory)
            page = self.page("reward", db)
            for lap, color in ((2, "銅"), (5, "銀"), (20, "銀"), (40, "金"), (55, "金")):
                self.assertIn(f"<dt>{lap}周目</dt><dd>{color}ダルマの鍵×1</dd>", page)
            self.assertIn("100両", page)
            self.assertIn("幻玉×900", page)
            self.assertIn("メール", page)
            row = next(r for r in admin_items.catalog(db)["items"] if r["item_id"] == 25)
            admin_items.save(db, 25, dict(row["values"], name="<i>鍵&</i>"), row["revision"])
            page = self.page("reward", db)
            self.assertIn("&lt;i&gt;鍵&amp;&lt;/i&gt;×1", page)
            self.assertNotIn("<i>鍵", page)

    def test_access_control_precedes_database_access(self):
        for enabled, access, code in ((False, None, 404), (True, 403, 403)):
            h = self.handler("/~app03/HTML/sugoroku/reward.php", enabled, access)
            account_handler.AccountHandler.do_GET(h)
            self.assertEqual(h.respond.call_args.args[0], code)
