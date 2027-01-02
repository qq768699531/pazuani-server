"""Published Android friend draw and related stock changes."""

from game import draw_pools
from concurrent.futures import ThreadPoolExecutor
import json
import logging
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tests import inventory_fixtures, player_fixtures
from database import core
from database.activities import Activities
from game import draw_settings as pool_forms
import database.gacha
from web import account_server
from game import character_definitions, character_inventory
from host import launcher
from tests import fixtures
from tests.isolated_server import run as run_isolated
from tests.mysql_instance import test_db
from tests.test_simulated_routes import SignedRequestCase


class GuideBootstrapTests(unittest.TestCase):
    def test_launcher_preserves_initialized_pools(self):
        runtime = Path(self.enterContext(tempfile.TemporaryDirectory()))
        db = test_db(runtime)
        fixtures.seed_guide_pools(db, character_definitions.load(db), startup=True)
        with (mock.patch.object(launcher.logging, "basicConfig"),
              mock.patch.object(logging.getLogger(), "addHandler"),
              mock.patch.object(account_server.AccountServer, "serve_forever")):
            run_isolated(runtime, port=0)
            entries = draw_pools.pools_for(db, "friend")
            self.assertEqual([r["id"] for r in entries["entries"]], [1, 5, 9, 13, 17])
            settings = database.gacha.configs(db)
            self.assertTrue(all(settings[k].enabled for k in ("friend", "black", "gold", "silver", "wonder",
                                                             "boss", "rare", "rare_10", "tough_medal")))
            self.assertFalse(any(settings[k].enabled for k in ("paid", "absolute", "medal")))
            empty = draw_pools.save_pools(db, "friend", [], entries["revision"], set())
            fixtures.open_pool(db, "black", [16])
            before = draw_pools.pools_for(db, "black")
            configs = database.gacha.configs(db)
            run_isolated(runtime, port=0)
            self.assertEqual(draw_pools.pools_for(db, "friend"), empty)
            self.assertEqual(draw_pools.pools_for(db, "black"), before)
            self.assertEqual(database.gacha.configs(db), configs)


class FriendDrawLiveTests(SignedRequestCase):

    def setUp(self):
        super().setUp()
        player_fixtures.mark_tutorial_complete(self.db, "1")

    def draw(self, count=1, **params):
        return self.post("request_friend_gacha", gacha_id=1, use_item=0, app_time=-1, num=count, **params)

    def panel(self):
        return self.post("request_gacha_param2")["friend"]

    def test_first_free_single_and_panel_then_use_points_for_ten(self):
        fixtures.open_pool(self.db, "friend", [73])
        with core.transaction(self.db, Activities) as tx:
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
        pool = draw_pools.pools_for(self.db, "friend")
        draw_pools.save_pools(self.db, "friend", [], pool["revision"], set())
        self.assertFalse(self.post("request_gacha_param2")["gachaPossible"])
        self.draw(http=409)
        self.assertEqual(self.draw(local_request_id="once"), value)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 2)

    def test_friend_stock_limit_keeps_points_and_free_draw(self):
        fixtures.open_pool(self.db, "friend", [73])
        for serial in range(149):
            unit = character_definitions.stock_character(self.catalog, 73, serial, db=self.db)
            inventory_fixtures.grant(self.db, "1", unit)
        page = self.panel()
        self.assertEqual((page["numExec"], page["lunch"]), (0, True))
        self.draw(http=409)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 150)
        self.assertTrue(self.panel()["lunch"])


class GuideDrawLiveTests(SignedRequestCase):

    def setUp(self):
        self.db = test_db(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = (b"local-cipher", b"local-signature", 63000)
        self.catalog = character_definitions.load(self.db)

    def test_scroll_rosters_and_campaign_costs(self):
        fixtures.seed_guide_pools(self.db, self.catalog, startup=True)
        character_inventory.acquire_starter(self.db, "1", 0, 1, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "1")
        silver = draw_pools.pools_for(self.db, "silver")["entries"]
        names = {self.catalog[r["id"]]["name"] for r in silver}
        self.assertTrue({"服部半蔵＋", "加藤清正＋"} <= names, names)
        self.assertTrue(all(name.endswith("＋") for name in names))
        for kind, item, single, batch in (("black", 22, 24, 999997), ("gold", 14, 16, 999999),
                                          ("silver", 15, 17, 999998)):
            with core.transaction(self.db, Activities) as tx:
                player_fixtures.grant_item(tx, "1", item, "巻物", 11, 65)
            for group, amount in ((single, 1), (batch, 10)):
                panel = self.post("request_gacha_param2")[kind]
                self.assertEqual((panel["num"], panel["nowCost"]), (11 if amount == 1 else 10, 1))
                units = self.post("request_campaign_gacha", gacha_id=group)["chara_array"]
                self.assertEqual(len(units), amount)
                if kind == "silver":
                    self.assertTrue(all(u["param"]["em_name"] in names for u in units))
            self.assertEqual(self.post("request_gacha_param2")[kind]["num"], 0)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 34)

    def test_repair_existing_silver_keeps_plus_cards_and_only_changes_silver(self):
        from game import draw_panels
        from tools import pool_expansion
        cards = pool_expansion.candidates()
        plus = [k for k, (s, _, n) in cards.items() if s == 5 and n.endswith("＋")][:137]
        ordinary = [k for k, (s, _, n) in cards.items() if s == 5 and not n.endswith("＋")][:145]
        self.assertEqual((len(plus), len(ordinary)), (137, 145))
        with core.connect(self.db) as db, db:
            db.executemany("UPDATE characters SET name=%s,star_id=5 WHERE id=%s",
                           [(cards[k][2], k) for k in plus + ordinary])
        self.catalog = character_definitions.load(self.db)
        fixtures.open_pool(self.db, "silver", plus + ordinary)
        fixtures.open_pool(self.db, "gold", ordinary)
        gold = draw_pools.pools_for(self.db, "gold")
        before = draw_pools.pools_for(self.db, "silver")
        legacy_offer, = draw_panels.public_offers(self.db, self.catalog, "silver")
        self.assertCountEqual(legacy_offer.pool, plus)
        preview = pool_expansion.repair_silver(self.db)
        self.assertEqual(draw_pools.pools_for(self.db, "silver"), before)
        self.assertEqual((preview["removed"], preview["added"]), (145, [393, 388]))
        with core.connect(self.db) as db, db:
            db.execute("UPDATE characters SET name='別名＋' WHERE id=%s", (plus[0],))
        with self.assertRaisesRegex(ValueError, "版本"):
            pool_expansion.repair_silver(self.db, expected=preview["revision"])
        with core.connect(self.db) as db, db:
            db.execute("UPDATE characters SET name=%s WHERE id=%s", (cards[plus[0]][2], plus[0]))
            db.execute("UPDATE draw_pool_config SET enabled=1 WHERE kind='black'")
        pool_expansion.repair_silver(self.db, expected=preview["revision"])
        with core.read(self.db) as db:
            self.assertTrue(draw_pools.config(db, "black").enabled)
        with self.assertRaisesRegex(ValueError, "版本"):
            pool_expansion.repair_silver(self.db, expected=preview["revision"])
        current = draw_pools.pools_for(self.db, "silver")
        self.assertEqual([e["id"] for e in current["entries"]], plus + [393, 388])
        recheck = pool_expansion.repair_silver(self.db)
        pool_expansion.repair_silver(self.db, expected=recheck["revision"])
        self.assertEqual(draw_pools.pools_for(self.db, "silver"), current)
        self.assertEqual(draw_pools.pools_for(self.db, "gold"), gold)
        offer, = draw_panels.public_offers(self.db, self.catalog, "silver")
        self.assertCountEqual(offer.pool, plus + [393, 388])
        character_inventory.acquire_starter(self.db, "1", 0, 1, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "1")
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", 15, "銀の巻物", 10, 58)
        with mock.patch("game.gacha.random.choices", return_value=[393, 388] * 5) as pick:
            units = self.post("request_campaign_gacha", gacha_id=999998)["chara_array"]
        self.assertEqual(pick.call_args.args[0], offer.pool)
        self.assertEqual(pick.call_args.kwargs["weights"], [offer.weights[k] for k in offer.pool])
        self.assertEqual([u["param"]["em_name"] for u in units], ["服部半蔵＋", "加藤清正＋"] * 5)

    def test_wonder_single_retries_after_failed_grant_and_preserves_element_forms(self):
        from game import gacha
        fixtures.seed_guide_pools(self.db, self.catalog, startup=True)
        character_inventory.acquire_starter(self.db, "1", 0, 1, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "1")
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", 17, "不可思議な神符", 1099, 140)
        panel = self.post("request_gacha_param2")["wonder"]
        self.assertEqual((panel["num"], panel["nowCost"], panel["numExec"]), (1099, 100, 1))
        roster = {r["id"] for r in draw_pools.pools_for(self.db, "wonder")["entries"]}
        self.assertTrue({1666, 1668, 791} <= roster)
        for start, name in ((200015, "ジョカ"), (200029, "八岐大蛇")):
            for attr, label in enumerate("炎氷嵐聖魔"):
                key = start + attr
                self.assertIn(key, roster)
                card = self.catalog[key]
                self.assertEqual((card["name"], card["star_level"], card["param"]["em_attribute"]),
                                 (name + "・" + label, 7, attr))
        with mock.patch.object(character_inventory.GrantBatch, "grant", side_effect=LookupError):
            with self.assertRaises(LookupError):
                gacha.draw(self.db, "1", 1, "retry", catalog=self.catalog, mode="campaign", group=25)
        self.assertEqual(self.post("request_gacha_param2")["wonder"], panel)
        args = dict(gacha_id=25, local_request_id="retry")
        result = self.post("request_campaign_gacha", **args)
        self.assertEqual(len(result["chara_array"]), 1)
        self.assertEqual(self.post("request_campaign_gacha", **args), result)
        self.assertEqual(self.post("request_gacha_param2")["wonder"]["num"], 999)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 2)

    def test_black_rechecks_named_six_star_forms_before_spending(self):
        character_inventory.acquire_starter(self.db, "1", 0, 1, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "1")
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", 22, "黒の巻物", 10, 65)
        fixtures.open_pool(self.db, "black", [4, 3, 424])
        self.assertEqual(self.post("request_gacha_param2")["black"]["numExec"], 10)
        self.catalog[4]["star_level"] = 5
        self.post("request_campaign_gacha", gacha_id=999997, expected=400)
        self.catalog[4]["star_level"] = 6
        self.assertEqual(self.post("request_gacha_param2")["black"]["num"], 10)
        units = self.post("request_campaign_gacha", gacha_id=999997)["chara_array"]
        self.assertEqual([u["char_id"] for u in units], [4] * 10)

    def test_starter_pools_keep_black_batch_and_daily_friend_draws_independent(self):
        fixtures.seed_guide_pools(self.db, self.catalog, startup=True)
        character_inventory.acquire_starter(self.db, "1", 0, 1, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "1")
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", 22, "黒の巻物", 10, 65)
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
        fixtures.seed_guide_pools(self.db, self.catalog, startup=True)
        entries = draw_pools.pools_for(self.db, "friend")
        self.assertEqual(entries["entries"], [dict(id=i, weight=1) for i in (1, 5, 9, 13, 17)])
        self.assertEqual([self.catalog[i]["name"] for i in (13, 17, 16, 20)],
                         ["茶々", "風魔忍者", "救世済民・顕如", "五代目風魔小太郎"])
        self.assertTrue(database.gacha.configs(self.db)["friend"].enabled)
        self.assertEqual([r["id"] for r in draw_pools.pools_for(self.db, "black")["entries"]],
                         [4, 8, 12, 16, 20])
        self.assertTrue(database.gacha.configs(self.db)["black"].enabled)
        empty = draw_pools.save_pools(self.db, "friend", [], entries["revision"], set())
        fixtures.seed_guide_pools(self.db, self.catalog)
        self.assertEqual(draw_pools.pools_for(self.db, "friend"), empty)
        draw_pools.delete_pool(self.db, "friend")
        fixtures.seed_guide_pools(self.db, self.catalog)
        self.assertNotIn("friend", database.gacha.configs(self.db))

    def test_fresh_guide_draws_and_capture_are_playable_without_operator_edits(self):
        self.assertEqual((self.catalog[162]["name"], self.catalog[143]["name"]),
                         ("吉法師", "甲斐の虎・武田信玄"))
        for key, book, name in ((142, 122, "武田信玄"), (149, 129, "上杉謙信"),
                                (156, 136, "伊達政宗"), (163, 143, "織田信長")):
            row = self.catalog[key]
            self.assertEqual((row["collection_no"], row["name"], row["star_level"]), (book, name, 5))
        fixtures.seed_guide_pools(self.db, self.catalog, startup=True)
        character_inventory.acquire_starter(self.db, "1", 0, 1, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "1")
        with core.transaction(self.db, Activities) as tx:
            for key in (22, 3):
                player_fixtures.grant_item(tx, "1", key, "券", 1, 65)
        self.assertTrue(self.post("request_gacha_param2")["friend"]["lunch"])
        self.post("request_friend_gacha", gacha_id=1, use_item=0, num=1, app_time=-1)
        self.post("request_friend_gacha", gacha_id=3, use_item=1, num=1, app_time=-1)
        self.post("request_campaign_gacha", gacha_id=24)
        boss = dict(chara_id=163, area_id=2003, chara_lv=3)
        self.post("request_boss_gacha", **boss, expected=400)
        def capture(key):
            with core.transaction(self.db, Activities) as tx:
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
        player_fixtures.mark_tutorial_complete(self.db, "1")
        available = (4, 8, 12, 16, 20)
        self.assertTrue(all(self.catalog[i]["star_level"] == 6 for i in available))
        fixtures.open_pool(self.db, "black", available)
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", 22, "黒の巻物", 1, 65)
        fixtures.seed_guide_pools(self.db, self.catalog)
        self.assertEqual(self.post("request_gacha_param2")["black"]["numExec"], 1)
        unit, = self.post("request_campaign_gacha", gacha_id=24)["chara_array"]
        self.assertIn(unit["char_id"], available)
        self.assertEqual(self.post("request_gacha_param2")["black"]["num"], 0)

    def test_real_support_credit_can_complete_one_draw_and_recruit_levels_starter(self):
        # Ordinary battles reserve the guaranteed raid ticket at useStamina.
        for i, key in enumerate((1, 5), 1):
            character_inventory.acquire_starter(self.db, str(i), i-1, key, self.catalog)
            player_fixtures.mark_tutorial_complete(self.db, str(i))
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        fixtures.open_pool(self.db, "friend", [1])
        settings = pool_forms.gacha_config(self.db, "friend")
        pool_forms.update_gacha_config(self.db, dict(daily_free=0), settings["revision"], "friend")
        with core.transaction(self.db, Activities) as tx:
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
