"""Published Android friend draw and related stock changes."""

from concurrent.futures import ThreadPoolExecutor
import json
import logging
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import database.activities
from admin import pools as pool_forms
import database.gacha
import database.player
from web import account_server
from game import character_definitions, character_inventory, gacha
from host import launcher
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
            settings = database.gacha.configs(db)
            self.assertTrue(all(settings[k].enabled for k in ("friend", "black", "boss", "rare", "rare_10")))
            self.assertFalse(any(settings[k].enabled for k in ("paid", "absolute", "medal", "tough_medal")))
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
        fixtures.open_pool(self.db, "absolute", [89])
        self.post("request_friend_gacha", gacha_id=3, use_item=1, app_time=-1, num=1, http=409)
        self.post("request_friend_gacha", gacha_id=26, use_item=1, app_time=-1, num=1, http=400)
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

    def test_starter_pools_keep_black_batch_and_daily_friend_draws_independent(self):
        database.player.initialize_saves(self.db)
        gacha.seed_guide_pools(self.db, self.catalog, startup=True)
        character_inventory.acquire_starter(self.db, "1", 0, 1, self.catalog)
        database.player.mark_tutorial_complete(self.db, "1")
        with database.activities.transaction(self.db) as tx:
            tx.grant_item("1", 22, "黒の巻物", 10, 65)
            tx.put("1", "friend", 100)

        def check_friend(balance, free):
            page = self.post("request_gacha_param2")["friend"]
            legacy = self.post("request_gacha_param")
            self.assertEqual((page["num"], legacy["friend_p"], self.post("request_mypage")["friend_p"]),
                             (balance,) * 3)
            self.assertEqual((page["lunch"], legacy["cost"]["lunch"]), (free, free))
            self.assertEqual(page["numExec"], int(free or balance >= 100))
            return page["numExec"]

        clock = self.enterContext(mock.patch("game.server_clock.unix_seconds", return_value=20_834 * 86400 - 1))
        page = self.post("request_gacha_param2")
        self.assertEqual((page["black"]["num"], page["black"]["numExec"]), (10, 10))
        batch = self.post("request_campaign_gacha", gacha_id=999997)
        seen = set()
        self.assertEqual(len(batch["chara_array"]), 10)
        self.assertEqual(len(batch["first_flag"]), 10)
        for unit, first in zip(batch["chara_array"], batch["first_flag"]):
            char = unit["char_id"]
            self.assertIn(char, (4, 8, 12, 16, 20))
            self.assertEqual(first, int(char not in seen))
            seen.add(char)
        self.assertEqual(self.post("request_gacha_param2")["black"]["num"], 0)
        args = dict(gacha_id=1, use_item=0, app_time=-1)
        for free in (True, False):
            num = check_friend(100, free)
            unit, = self.post("request_friend_gacha", **args, num=num)["chara_array"]
            self.assertIn(unit["char_id"], (1, 5, 9, 13, 17))
        check_friend(0, False)
        self.post("request_friend_gacha", **args, num=1, expected=2002)
        clock.return_value += 1
        self.post("request_friend_gacha", **args, num=check_friend(0, True))
        check_friend(0, False)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 14)

    def test_seed_opens_non_payment_draws_and_respects_manual_empty_and_deleted_pools(self):
        settings = database.gacha.configs(self.db)
        self.assertFalse(any("模擬決済" in row.description or "演習" in row.title
                             for row in settings.values()))
        gacha.seed_guide_pools(self.db, self.catalog, startup=True)
        entries = database.gacha.pools_for(self.db, "friend")
        self.assertEqual(entries["entries"], [dict(id=i, weight=1) for i in (1, 5, 9, 13, 17)])
        self.assertTrue(self.fresh)
        self.assertEqual([self.catalog[i]["name"] for i in (13, 17, 16, 20)],
                         ["茶々", "風魔忍者", "救世済民・顕如", "五代目風魔小太郎"])
        self.assertTrue(database.gacha.configs(self.db)["friend"].enabled)
        self.assertEqual([r["id"] for r in database.gacha.pools_for(self.db, "black")["entries"]],
                         [4, 8, 12, 16, 20])
        self.assertTrue(database.gacha.configs(self.db)["black"].enabled)
        empty = database.gacha.save_pools(self.db, "friend", [], entries["revision"], set())
        self.assertFalse(gacha.initialize(self.db))
        gacha.seed_guide_pools(self.db, self.catalog)
        self.assertEqual(database.gacha.pools_for(self.db, "friend"), empty)
        database.gacha.delete_pool(self.db, "friend")
        self.assertFalse(gacha.initialize(self.db))
        gacha.seed_guide_pools(self.db, self.catalog)
        self.assertNotIn("friend", database.gacha.configs(self.db))

    def test_fresh_guide_draws_and_capture_are_playable_without_operator_edits(self):
        self.assertEqual((self.catalog[162]["name"], self.catalog[143]["name"]),
                         ("吉法師", "甲斐の虎・武田信玄"))
        for key, book, name in ((142, 122, "武田信玄"), (149, 129, "上杉謙信"),
                                (156, 136, "伊達政宗"), (163, 143, "織田信長")):
            row = self.catalog[key]
            self.assertEqual((row["collection_no"], row["name"], row["star_level"]), (book, name, 5))
        gacha.seed_guide_pools(self.db, self.catalog, startup=True)
        character_inventory.acquire_starter(self.db, "1", 0, 1, self.catalog)
        database.player.mark_tutorial_complete(self.db, "1")
        with database.activities.transaction(self.db) as tx:
            for key in (22, 3):
                tx.grant_item("1", key, "券", 1, 65)
        self.assertTrue(self.post("request_gacha_param2")["friend"]["lunch"])
        self.post("request_friend_gacha", gacha_id=1, use_item=0, num=1, app_time=-1)
        self.post("request_friend_gacha", gacha_id=3, use_item=1, num=1, app_time=-1)
        self.post("request_campaign_gacha", gacha_id=24)
        boss = dict(chara_id=163, area_id=2003, chara_lv=3)
        self.post("request_boss_gacha", **boss, expected=400)
        def capture(key):
            with database.activities.transaction(self.db) as tx:
                tx.store("1", "battle.capture", dict(char=163, area=2003, level=3, key=key))
        capture("first")
        self.assertEqual(self.post("request_boss_get_gacha_param", **boss)["cost"], 0)
        self.post("create_bill_boss_gacha", **boss, expected=400)
        self.post("request_boss_gacha", **dict(boss, area_id=2006), expected=400)
        first = self.post("request_boss_gacha", **boss, local_request_id="first")
        self.assertEqual(first, self.post("request_boss_gacha", **boss, local_request_id="first"))
        self.post("request_boss_gacha", **boss, expected=400)
        capture("second")
        self.assertGreater(self.post("request_boss_get_gacha_param", **boss)["cost"], 0)
        self.post("request_boss_gacha", **boss, expected=400)
        old = self.post("create_bill_boss_gacha", **boss)["id"]
        capture("third")
        from client import mobage_bank
        with self.assertRaises(LookupError):
            mobage_bank.handle(self.db, "1", mobage_bank.CONTINUE, dict(transaction_id=old))
        self.post("apply_bill_boss_gacha", transaction_id=old, expected=400)
        new = self.post("create_bill_boss_gacha", **boss)["id"]
        self.assertNotEqual(old, new)
        self.assertEqual(mobage_bank.handle(self.db, "1", mobage_bank.PENDING, {})["transaction_id"], new)
        result = self.post("apply_bill_boss_gacha", transaction_id=new)
        self.assertEqual(self.post("apply_bill_boss_gacha", transaction_id=new), result)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 6)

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
        # Ordinary battles reserve the guaranteed raid ticket at useStamina.
        database.player.initialize_saves(self.db)
        for i, key in enumerate((1, 5), 1):
            character_inventory.acquire_starter(self.db, str(i), i-1, key, self.catalog)
            database.player.mark_tutorial_complete(self.db, str(i))
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        fixtures.open_pool(self.db, "friend", [1])
        settings = pool_forms.gacha_config(self.db, "friend")
        pool_forms.update_gacha_config(self.db, dict(daily_free=0), settings["revision"], "friend")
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
