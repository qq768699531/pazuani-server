"""Published v63000 black scroll page and campaign draw."""

from game import draw_pools
from concurrent.futures import ThreadPoolExecutor

from tests import player_fixtures
from database import core
from database.activities import Activities
from game import tutorial_catalog
from tests import fixtures, test_character_definitions, test_simulated_routes


class BlackScrollTests(test_simulated_routes.SignedRequestCase):
    def setUp(self):
        super().setUp()
        for key in (73, 89):
            self.catalog[key]["star_level"] = 6

    def test_only_one_parallel_draw_can_spend_the_actual_tutorial_reward(self):
        self.tutorial_definitions = tutorial_catalog.parse(
            test_character_definitions.tutorial_rows(), self.catalog)
        self.post("request_set_adv_part_play_flag", adv_part_id=6, event_type=1)
        self.post("request_new_tutorial", cam_mode=False)
        self.post("request_battle_clr", btlclr_json='{"area_id":1}', b_survival=2,
                  b_sugoroku=0, sugoroku_id=0, puzzle_mission_clear_num=0, medal_boost_rate=1.0)
        self.post("request_set_adv_part_play_flag", adv_part_id=6, event_type=2)
        self.post("request_tutorial_clear")
        self.assertFalse(self.post("request_gacha_param2")["gachaPossible"])
        fixtures.open_pool(self.db, "black", [73])
        self.assertEqual(self.post("request_gacha_param2")["black"]["num"], 1)

        def draw(_):
            # Independent requests may see either result, but only one may commit.
            return self.post("request_campaign_gacha", gacha_id=24, expected=(0, 2002))

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(draw, range(2)))
        self.assertEqual(sum("chara_array" in r for r in results), 1)
        self.post("request_tutorial_clear")
        self.assertEqual(self.post("request_gacha_param2")["black"]["num"], 0)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 2)

    def test_recheck_pool_after_page_load_and_retry_last_scroll(self):
        self.grant_scrolls(1)
        fixtures.open_pool(self.db, "black", [73])
        self.assertEqual(self.post("request_gacha_param2")["black"]["numExec"], 1)
        previous = draw_pools.pools_for(self.db, "black")
        draw_pools.save_pools(self.db, "black", [], previous["revision"], {73})
        self.post("request_campaign_gacha", gacha_id=24, expected=400)
        fixtures.open_pool(self.db, "black", [89])
        self.catalog[89]["resource_only"] = True
        self.post("request_campaign_gacha", gacha_id=24, expected=400)
        self.catalog[89]["resource_only"] = False
        self.post("request_campaign_gacha", gacha_id=999997, expected=2002)
        result = self.post("request_campaign_gacha", gacha_id=24)
        self.assertEqual(result["chara_array"][0]["char_id"], 89)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 2)

    def test_black_scroll_overflow_guard_uses_the_pre_draw_count(self):
        fixtures.open_pool(self.db, "black", [73])
        self.grant_scrolls(150)
        self.assertEqual(self.post("request_mypage")["user_status"]["storage"], 100)
        # The client checks current stock against storage + 50, before the next draw.
        for _ in range(14):
            draw = self.post("request_campaign_gacha", gacha_id=999997)
            self.assertEqual(len(draw["chara_array"]), 10)
        for _ in range(9):
            self.post("request_campaign_gacha", gacha_id=24)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 150)
        self.post("request_campaign_gacha", gacha_id=24, expected=400)
        panel = self.post("request_gacha_param2")["black"]
        self.assertEqual((panel["num"], panel["numExec"]), (1, 0))

    def test_other_campaign_and_paid_tabs_cannot_consume_a_black_scroll(self):
        self.grant_scrolls(1)
        for kind in ("gold", "rare", "stepup", "absolute"):
            fixtures.open_pool(self.db, kind, [89])
        page = self.post("request_gacha_param2")
        self.assertTrue(page["gachaPossible"])
        self.assertIsNone(page["absolute"])
        self.assertEqual((page["rare"]["num"], page["stepup"][0]["num"]), (0, 0))
        before = self.post("request_user_item")
        for group in (1, 17, 24, 25, 32, 33, 999997, 987654):
            self.post("request_campaign_gacha", gacha_id=group, expected=400)
        for group in (16, 999999):
            self.post("request_campaign_gacha", gacha_id=group, expected=2002)
        self.post("request_campaign_gacha", gacha_id=True, http=400)
        self.post("request_campaign_gacha", http=400)
        self.post("request_stepup_gacha", gacha_id=1, real_gacha_id=1, isUseItem=True,
                  select_stepup=True, expected=2002)
        for action in ("create_bill_gacha", "apply_bill_gacha"):
            self.post(action, gacha_id=1, expected=400)
            self.assertEqual(self.last_header["description"], "Unavailable")
        self.assertEqual(self.post("request_user_item"), before)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 1)

    def test_one_scroll_moves_one_configured_character_into_stock_and_the_book(self):
        fixtures.open_pool(self.db, "black", [73])
        self.grant_scrolls(1)
        draw = self.post("request_campaign_gacha", gacha_id=24)
        self.assertEqual(draw["first_flag"], [1])
        self.assertEqual([row["char_id"] for row in draw["chara_array"]], [73])
        self.assertEqual(self.post("request_gacha_param2")["black"]["num"], 0)
        self.post("request_campaign_gacha", gacha_id=24, expected=2002)
        stock = self.post("request_stock")["stock_array"]
        self.assertEqual(sorted(row["char_id"] for row in stock), [41, 73])
        found = next(r for r in self.post("request_dukan")["chara_array"] if r["param"]["em_id"] == 73)
        self.assertTrue(found["find_flag"] and found["got_flag"])
        items = {r["item_id"]: r["num"] for r in self.post("request_user_item")["user_items"]}
        self.assertEqual((items[16], items.get(22, 0)), (10, 0))

    def grant_scrolls(self, count):
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", 22, "黒の巻物", count, 65)
            player_fixtures.grant_item(tx, "1", 16, "other", 10, 59)

    def test_page_keeps_configured_black_and_gold_balances_separate(self):
        self.grant_scrolls(1)
        fixtures.open_pool(self.db, "gold", [89])
        page = self.post("request_gacha_param2")
        self.assertTrue(page["gachaPossible"])
        self.assertEqual(page["gold"]["numExec"], 0)
        fixtures.open_pool(self.db, "black", [73])
        page = self.post("request_gacha_param2")
        self.assertTrue(page["gachaPossible"])
        tab = page["black"]
        self.assertEqual((tab["num"], tab["defCost"], tab["nowCost"], tab["numExec"]), (1, 1, 1, 1))
        self.assertEqual(self.post("request_gacha_param2", "2")["black"]["num"], 0)
        self.catalog[73]["resource_only"] = True
        page = self.post("request_gacha_param2")
        self.assertTrue(page["gachaPossible"])
        self.assertEqual(page["black"]["numExec"], 0)
        self.catalog[89]["resource_only"] = True
        self.assertFalse(self.post("request_gacha_param2")["gachaPossible"])
