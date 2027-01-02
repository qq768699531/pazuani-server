"""Read the same weights as the draw, through the WebView HTTP handler."""

from tools import initial_data
from tests import fixtures
import tempfile
import unittest

from database import core
from database.activities import Activities
from game import draw_pools as pools
from game import draw_settings as pool_forms
from web import account_handler
from tests import test_news_route
from tests.mysql_instance import test_db


class DrawPages(unittest.TestCase):
    handler = test_news_route.NewsRouteTests.handler

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = test_db(directory.name)
        self.catalog = {key: dict(name=f"武将<{key}>", model_id=key, star_level=stars,
                                  param=dict(rarity_id=stars), awake_param={})
                        for roster in (*initial_data.GUIDE_POOLS.values(), initial_data.SENGOKU_ROSTER,
                                       initial_data.STEPUP_ROSTER) for key, stars in roster.items()}
        for key in initial_data.GUIDE_POOLS["silver"]:
            self.catalog[key]["name"] += "＋"
        fixtures.seed_guide_pools(self.db, self.catalog, startup=True)

    def page(self, name):
        handler = self.handler(f"/~app03/HTML/{name}.php?signature=secret-value&user_id=123456789")
        handler.server.db = self.db
        handler.server.character_catalog = self.catalog
        account_handler.AccountHandler.do_GET(handler)
        handler.send_response.assert_called_once_with(200)
        body = handler.wfile.getvalue()
        headers = dict(c.args for c in handler.send_header.call_args_list)
        self.assertEqual(headers["Content-Length"], str(len(body)))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertNotIn(b"secret-value", body)
        self.assertNotIn(b"123456789", body)
        self.assertIn("現行サーバー", body.decode())
        return body.decode()

    def test_rates_use_actual_eligible_weights_and_close_immediately(self):
        members = [dict(id=key, weight=n) for key, n in ((142, 1), (149, 3), (156, 9))]
        pools.save_pools(self.db, "gold", members, 1, set(self.catalog))
        self.catalog[156]["resource_only"] = True
        page = self.page("gold_gacha_index_v53000")
        self.assertIn("武将&lt;142&gt;", page)
        self.assertNotIn("武将<142>", page)
        self.assertIn("25.0000%", page)
        self.assertIn("75.0000%", page)
        self.assertNotIn("武将&lt;156&gt;", page)
        row = pool_forms.gacha_config(self.db, "gold")
        pool_forms.update_gacha_config(self.db, {"enabled": False}, row["revision"], "gold")
        closed = self.page("gold_gacha_index_v53000")
        self.assertIn("開催されていません", closed)
        self.assertNotIn("25.0000%", closed)

    def test_client_draw_links_show_only_active_pools_and_real_bonuses(self):
        for name in ("rare_gacha_table_v49100", "rare_sengoku_gacha_table_v49100",
                     "rare_sengoku_10_gacha_table_v49100", "wonder_gacha_index_v49100",
                     "silver_gacha_index_v53000", "black_gacha_index_v53000",
                     "friend_gacha_index_v57000", "boss_gacha_table", "campaign_gacha"):
            with self.subTest(name=name):
                self.assertIn("武将&lt;", self.page(name))
        self.assertIn("強敵幻玉", self.page("box_gacha_index"))
        rare = self.page("rare_10_gacha_table_v49100")
        self.assertIn("11回目", rare)
        self.assertIn("★5", rare)
        self.assertIn("確定枠", rare)
        for name in ("stepup_gacha_table_v45000", "stepup_gacha_index_v42000", "select_stepup_gacha_page"):
            panel = self.page(name)
            self.assertIn("武将&lt;9497&gt;", panel)
            self.assertIn("3回目", panel)
            for key in ("銅", "銀", "金"):
                self.assertIn(f"{key}ダルマの鍵×1", panel)
        self.assertIn("開催されていません", self.page("absolute_gacha_table_v49100"))
        self.assertNotIn("武将&lt;", self.page("sengoku_special_prize_information"))

    def test_bag_contents_and_access_are_independent_of_player(self):
        body = self.page("sengoku_lucky_bag_contents")
        for name in ("士気回復薬", "闘志回復薬（大）", "銀ダルマの鍵"):
            self.assertIn(name + "×1", body)
        for enabled, access, status in ((False, None, 404), (True, 403, 403)):
            handler = self.handler("/~app03/HTML/box_gacha_index.php", enabled, access)
            account_handler.AccountHandler.do_GET(handler)
            self.assertEqual(handler.respond.call_args.args[0], status)
            handler.send_response.assert_not_called()

    def test_step_selector_does_not_render_a_partial_bonus_table(self):
        with core.transaction(self.db, Activities) as tx:
            tx.connection.execute("DELETE FROM item_master WHERE item_id=27")
        panel = self.page("select_stepup_gacha_page")
        self.assertIn("開催されていません", panel)
        self.assertNotIn("ダルマの鍵", panel)
        self.assertIn("強敵幻玉", self.page("box_gacha_index"))
