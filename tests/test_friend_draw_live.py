"""Published Android friend draw and related stock changes."""

from concurrent.futures import ThreadPoolExecutor
import json
import logging
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import database.activities
from database import admin_player
import database.gacha
import database.player
from game import account_server, character_definitions, character_inventory, gacha, launcher
from tests import fixtures
from tests.isolated_server import run as run_isolated
from tests.mysql_instance import test_db
from tests.test_simulated_routes import SignedRequestCase


class GuideBootstrapTests(unittest.TestCase):
    def test_real_launcher_only_seeds_first_install(self):
        runtime = Path(self.enterContext(tempfile.TemporaryDirectory()))
        db = test_db(runtime)
        with (mock.patch.object(launcher.logging, "basicConfig"),
              mock.patch.object(logging.getLogger(), "addHandler"),
              mock.patch.object(account_server.AccountServer, "serve_forever"),
              mock.patch.object(gacha, "seed_guide_pools", wraps=gacha.seed_guide_pools) as seed):
            run_isolated(runtime, port=0)
            seed.assert_called_once()
            entries = database.gacha.pools_for(db, "friend")
            self.assertEqual([r["id"] for r in entries["entries"]], [1, 5, 9, 13, 17])
            self.assertFalse(any(pool.enabled for pool in database.gacha.configs(db).values()))
            empty = database.gacha.save_pools(db, "friend", [], entries["revision"], set())
            fixtures.open_pool(db, "black", [16])
            before = database.gacha.pools_for(db, "black")
            configs = database.gacha.configs(db)
            run_isolated(runtime, port=0)
            seed.assert_called_once()
            self.assertEqual(database.gacha.pools_for(db, "friend"), empty)
            self.assertEqual(database.gacha.pools_for(db, "black"), before)
            self.assertEqual(database.gacha.configs(db), configs)


class FriendDrawLiveTests(SignedRequestCase):
    placeholder_defaults = False

    def setUp(self):
        super().setUp()
        database.player.mark_tutorial_complete(self.db, "1")

    def draw(self, count=1, **params):
        return self.post("request_friend_gacha", gacha_id=1, use_item=0, app_time=-1, num=count, **params)

    def panel(self):
        return self.post("request_gacha_param2")["friend"]

    def test_first_free_single_and_panel_then_use_points_for_ten(self):
        fixtures.open_pool(self.db, "friend", [73])
        with database.activities.transaction(self.db) as tx:
            tx.put("1", "friend", 1000)
        page = self.panel()
        self.assertEqual((page["num"], page["lunch"], page["numExec"], page["nowCost"]), (1000, True, 1, 0))
        first = self.draw()
        self.assertEqual(first["first_flag"], [1])
        self.assertEqual(first["chara_array"][0]["char_id"], 73)
        page = self.panel()
        self.assertEqual((page["num"], page["lunch"], page["numExec"], page["nowCost"]),
                         (1000, False, 10, 100))
        ten = self.draw(10)
        self.assertEqual([c["serial_no"] for c in ten["chara_array"]], list(range(1, 11)))
        self.assertEqual(ten["first_flag"], [0] * 10)
        self.assertEqual(self.panel()["num"], 0)
        self.draw(expected=2002)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 12)

    def test_two_concurrent_attempts_can_only_use_one_free_draw(self):
        fixtures.open_pool(self.db, "friend", [73])
        with ThreadPoolExecutor(max_workers=2) as pool:
            draws = list(pool.map(lambda _: self.draw(expected=(0, 2002)), range(2)))
        self.assertEqual(sum("chara_array" in r for r in draws), 1)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 2)

    def test_mode_cannot_unlock_other_tabs_and_receipts_survive_pool_closure(self):
        fixtures.open_pool(self.db, "friend", [73])
        fixtures.open_pool(self.db, "rare", [89])
        self.post("request_friend_gacha", gacha_id=3, use_item=1, app_time=-1, num=1, expected=400)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 1)
        self.assertTrue(self.panel()["lunch"])
        value = self.draw(local_request_id="once")
        pool = database.gacha.pools_for(self.db, "friend")
        database.gacha.save_pools(self.db, "friend", [], pool["revision"], set())
        self.assertFalse(self.post("request_gacha_param2")["gachaPossible"])
        self.draw(http=409)
        self.assertEqual(self.draw(local_request_id="once"), value)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 2)

    def test_friend_stock_limit_keeps_points_and_free_draw(self):
        fixtures.open_pool(self.db, "friend", [73])
        for serial in range(149):
            unit = character_definitions.stock_character(self.catalog, 73, serial, db=self.db)
            character_inventory.grant(self.db, "1", unit)
        page = self.panel()
        self.assertEqual((page["numExec"], page["lunch"]), (0, True))
        self.draw(http=409)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 150)
        self.assertTrue(self.panel()["lunch"])


class GuideDrawLiveTests(SignedRequestCase):
    placeholder_defaults = False

    def setUp(self):
        self.db = test_db(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = (b"local-cipher", b"local-signature", 63000)
        self.catalog = character_definitions.load(self.db)
        self.fresh = gacha.initialize(self.db)

    def test_seed_keeps_draws_closed_and_respects_manual_empty_and_deleted_pools(self):
        gacha.seed_guide_pools(self.db, self.catalog)
        entries = database.gacha.pools_for(self.db, "friend")
        self.assertEqual(entries["entries"], [dict(id=i, weight=1) for i in (1, 5, 9, 13, 17)])
        self.assertTrue(self.fresh)
        self.assertEqual([self.catalog[i]["name"] for i in (13, 17, 16, 20)],
                         ["茶々", "風魔忍者", "救世済民・顕如", "五代目風魔小太郎"])
        self.assertFalse(database.gacha.configs(self.db)["friend"].enabled)
        self.assertFalse(database.gacha.pools_for(self.db, "black")["entries"])
        self.assertFalse(database.gacha.configs(self.db)["black"].enabled)
        empty = database.gacha.save_pools(self.db, "friend", [], entries["revision"], set())
        self.assertFalse(gacha.initialize(self.db))
        gacha.seed_guide_pools(self.db, self.catalog)
        self.assertEqual(database.gacha.pools_for(self.db, "friend"), empty)
        database.gacha.delete_pool(self.db, "friend")
        self.assertFalse(gacha.initialize(self.db))
        gacha.seed_guide_pools(self.db, self.catalog)
        self.assertNotIn("friend", database.gacha.configs(self.db))

    def test_black_scroll_manual_pool_uses_verified_six_star_forms(self):
        character_inventory.acquire_starter(self.db, "1", 0, 1, self.catalog)
        database.player.mark_tutorial_complete(self.db, "1")
        available = (4, 8, 12, 16, 20)
        self.assertTrue(all(self.catalog[i]["star_level"] == 6 for i in available))
        fixtures.open_pool(self.db, "black", available)
        with database.activities.transaction(self.db) as tx:
            tx.grant_item("1", 22, "黒の巻物", 1, 65)
        self.assertFalse(gacha.initialize(self.db))
        gacha.seed_guide_pools(self.db, self.catalog)
        self.assertEqual(self.post("request_gacha_param2")["black"]["numExec"], 1)
        unit, = self.post("request_campaign_gacha", gacha_id=24)["chara_array"]
        self.assertIn(unit["char_id"], available)
        self.assertEqual(self.post("request_gacha_param2")["black"]["num"], 0)

    def test_real_support_credit_can_complete_one_draw_and_recruit_levels_starter(self):
        for i, key in enumerate((1, 5), 1):
            character_inventory.acquire_starter(self.db, str(i), i-1, key, self.catalog)
            database.player.mark_tutorial_complete(self.db, str(i))
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        fixtures.open_pool(self.db, "friend", [1])
        settings = admin_player.gacha_config(self.db, "friend")
        admin_player.update_gacha_config(self.db, dict(daily_free=0), settings["revision"], "friend")
        with database.activities.transaction(self.db) as tx:
            tx.put("1", "friend", 90)
        self.assertEqual(self.post("request_gacha_param2")["friend"]["numExec"], 0)
        start = dict(cam_mode=False, area_id=2001)
        self.post("request_battleSeq", **start, help_user_id=2)
        self.post("request_useStamina", **start, use_stamina=-1)
        clear = self.post("request_battle_clr", btlclr_json='{"area_id":2001}', b_survival=0,
                          b_sugoroku=0, sugoroku_id=0, puzzle_mission_clear_num=0, medal_boost_rate=1.0)
        unit, = clear["chara_array"]
        self.assertEqual(unit["char_id"], 21)
        support = self.post("request_support_bonus", myId=1, tgtId=2, isFriend=True, point=10)
        self.assertEqual(support["friend_p_new"], 100)
        page = self.post("request_gacha_param2")["friend"]
        self.assertEqual((page["num"], page["numExec"], page["lunch"]), (100, 1, False))
        self.post("request_friend_gacha", gacha_id=1, use_item=0, num=1, app_time=-1)
        notice = self.post("request_support_notice")
        self.assertEqual((notice["nowPoint"], notice["gachaPoint"]), (0, 100))
        self.assertEqual(self.post("request_support_notice", "2")["nowPoint"], 10)
        body = dict(char_id=1, serial_no=0, material=[dict(char_id=21, serial_no=unit["serial_no"])])
        improved = self.post("request_synth", synth_json=json.dumps(body))
        self.assertGreater(improved["new_param"]["lv"], 1)
        self.assertEqual(self.post("request_equip_data")["equipData"]["tbl_list"][0]["charaList"][0]["lv"],
                         improved["new_param"]["lv"])
