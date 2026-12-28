"""Android 6.3 production dispatch, with isolated saves and no payment provider."""
from concurrent.futures import ThreadPoolExecutor

import database.activities
from database import player
from game import battles, gacha, mobage_billing, shop_limits, wallet
from game.network_response import NETWORK_RESPONSE_ID
from tests import fixtures
from tests.test_simulated_routes import SignedRequestCase


class ShopLiveTests(SignedRequestCase):
    placeholder_defaults = False

    def setUp(self):
        super().setUp()
        player.mark_tutorial_complete(self.db, "1")

    def grant(self, item, count=1):
        with database.activities.transaction(self.db) as tx:
            tx.grant_item("1", item, "fixture", count, 1)

    def count(self, item):
        with database.activities.transaction(self.db) as tx:
            return tx.item_count("1", item)

    def test_first_capture_is_free_once_per_target_not_per_login(self):
        with database.activities.transaction(self.db) as tx:
            self.assertTrue(gacha.boss_free(tx, "1", 163))
            tx.put("1", "boss.draw.163", 1)
        with database.activities.transaction(self.db) as tx:
            self.assertFalse(gacha.boss_free(tx, "1", 163))
            self.assertTrue(gacha.boss_free(tx, "1", 149))
            self.assertTrue(gacha.boss_free(tx, "2", 163))

    def test_purchase_requires_a_provider_even_if_called_directly(self):
        before = wallet.balance(self.db, "1")
        for mode, args in (("item", dict(sale_id=0, quantity=1, sub_id=-1)),
                           ("gacha", dict(gacha_id=3, num=1)),
                           ("stepup_gacha", dict(gacha_id=1, real_gacha_id=1,
                                                 isUseItem=False, select_stepup=True))):
            action = "create_bill_" + mode
            self.post(action, **args, expected=400)
            with self.assertRaises(LookupError):
                mobage_billing.create(self.db, "1", action, args, self.catalog)
        for mode in ("item", "item_unity", "gacha", "stepup_gacha"):
            action = "apply_bill_" + mode
            args = dict(transaction_id="local-" + "f" * 32)
            self.post(action, **args, expected=400)
            with self.assertRaises(LookupError):
                mobage_billing.apply(self.db, "1", action, args, self.catalog)
        self.assertEqual(wallet.balance(self.db, "1"), before)
        self.assertEqual(self.post("request_mypage")["user_status"]["storage"], 100)
        self.assertEqual(self.post("request_shop_item")["shop_items"], [])
        self.assertEqual(self.post("request_shop_lucky_bag")["m_bag_list"], [])
        self.post("request_shop_lucky_bag_contents", bag_id=1, expected=400)

    def test_expansion_consumes_only_inventory_and_enforces_saved_limits(self):
        for kind, field, key, limit, quantity in (
                (2, "storage", "capacity", shop_limits.ROOM_LIMIT, 2),
                (37, "evo_item_max", "evo_capacity", shop_limits.EVO_ITEM_LIMIT, 1)):
            self.grant(kind, quantity + 1)
            with database.activities.transaction(self.db) as tx:
                before = shop_limits.saved_limits(tx, "1")[field]
            self.post("request_use_item", item_id=kind, num=quantity)
            with database.activities.transaction(self.db) as tx:
                self.assertEqual(shop_limits.saved_limits(tx, "1")[field], before + quantity * (5 if kind == 2 else 1))
                tx.put("1", key, limit - before)
            self.post("request_use_item", item_id=kind, num=1, expected=2002)
            self.assertEqual(self.count(kind), 1)

    def test_recovery_is_transactional_and_full_resources_do_not_consume_items(self):
        with database.activities.transaction(self.db) as tx:
            battles.spend(tx, "1", "stamina", 1)
            battles.spend(tx, "1", "bp", 2)
        self.grant(0, 2)
        self.grant(11, 3)
        self.grant(12)
        self.assertEqual(self.post("request_use_item", item_id=0, num=1)["now_stamina"], 20)
        self.post("request_use_item", item_id=0, num=1, expected=2002)
        self.post("request_use_item", item_id=11, num=3, expected=2002)
        self.assertEqual(self.post("request_use_item", item_id=11, num=1)["now_bp"], 2)
        self.assertEqual(self.post("request_use_item", item_id=12, num=1)["now_bp"], 3)
        self.assertEqual([self.count(k) for k in (0, 11, 12)], [1, 2, 0])

    def test_exchange_uses_live_materials_and_master_items(self):
        def offers(page):
            return self.post("request_exchange_anitama", exchange_type=page)["m_exchange_list"]
        materials, items = offers(1), offers(2)
        self.assertEqual(len(materials), 35)
        material = next(m for m in materials if m["em_item_id"] == 1001)
        self.assertEqual(material["name"], "炎丸薬")
        item = next(m for m in items if m["em_item_id"] == 3)
        with database.activities.transaction(self.db) as tx:
            wallet.change(tx, "1", anitama=material["em_price"] + item["em_price"])
        self.post("request_exchange_anitama_execute", em_id=material["em_id"])
        self.post("request_exchange_anitama_execute", em_id=item["em_id"])
        self.assertEqual(self.count(3), 1)
        held, = self.post("request_evo_item_stock")["item_array"]
        self.assertEqual((held["evo_item_id"], held["evo_item_num"]), (1001, 1))
        self.post("request_exchange_anitama_chara_status", em_id=41, expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_INVALID)
        self.post("request_exchange_anitama_execute", em_id=41, expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_INVALID)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 1)

    def test_dark_and_holy_material_icons_and_categories_survive_exchange(self):
        offers = {row["em_item_id"]: row for row in
                  self.post("request_exchange_anitama", exchange_type=1)["m_exchange_list"]}
        pages = ((1031, "魔", [29, 30, 32, 33, 34, 35, 36]), (1041, "聖", [37, 38, 40, 41, 42, 43, 44]))
        for first, attribute, icons in pages:
            labels = ("丸薬", "の枝", "の般若仮面", "の家紋", "の魂", "の印籠", "の神酒")
            for index, (label, icon) in enumerate(zip(labels, icons)):
                self.assertIn(first + index, offers)
                row = offers[first + index]
                self.assertEqual((row["name"], row["icon_id"]), (attribute + label, icon))
        with database.activities.transaction(self.db) as tx:
            wallet.change(tx, "1", anitama=offers[1034]["em_price"] + offers[1045]["em_price"])
        for key in (1034, 1045):
            self.post("request_exchange_anitama_execute", em_id=offers[key]["em_id"])
        stock = self.post("request_evo_item_stock")["item_array"]
        self.assertCountEqual([(r["evo_item_id"], r["ctgry_id"], r["icon_id"]) for r in stock],
                              [(1034, 4, 33), (1045, 5, 42)])

    def test_parallel_exchange_cannot_spend_the_same_balance(self):
        row = self.post("request_exchange_anitama", exchange_type=2)["m_exchange_list"][0]
        with database.activities.transaction(self.db) as tx:
            old = tx.wallet_balance("1")
            wallet.change(tx, "1", anitama=row["em_price"] - (old[1] if old else 0))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.post(
                "request_exchange_anitama_execute", em_id=row["em_id"],
                expected=(NETWORK_RESPONSE_ID.RESPONSE_OK,
                          NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_NOANITAMA)), range(2)))
        self.assertEqual(sum("new_anitama" in r for r in results), 1)
        self.assertEqual(self.count(row["em_item_id"]), 1)

    def test_new_save_can_exchange_a_real_expansion_or_campaign_ticket_and_consume_it(self):
        rows = {row["em_item_id"]: row for row in
                self.post("request_exchange_anitama", exchange_type=2)["m_exchange_list"]}
        self.assertTrue({2, 5, 6, 7, 11, 12, 14, 15, 17, 18, 19, 25, 37} <= rows.keys())
        self.assertEqual([rows[k]["icon_id"] for k in (2, 11, 12, 14, 15, 17, 25)],
                         [47, 55, 56, 57, 58, 140, 180])
        with database.activities.transaction(self.db) as tx:
            wallet.change(tx, "1", anitama=rows[2]["em_price"] + rows[14]["em_price"])
        for key in (2, 14):
            self.post("request_exchange_anitama_execute", em_id=rows[key]["em_id"])
        self.post("request_use_item", item_id=2, num=1)
        self.assertEqual(self.post("request_mypage")["user_status"]["storage"], 105)
        fixtures.open_pool(self.db, "gold", [73])
        self.post("request_campaign_gacha", gacha_id=16)
        self.assertEqual((self.count(2), self.count(14)), (0, 0))

    def test_ticket_tabs_use_existing_balances_only_and_replay_the_grant(self):
        for kind, group, item, size in (("rare", 3, 3, 1), ("rare_10", 5, 4, 10),
                                        ("sengoku", 28, 24, 3), ("sengoku10", 30, 29, 10)):
            fixtures.open_pool(self.db, kind, [73])
            self.grant(item)
            args = dict(gacha_id=group, use_item=1, num=1, app_time=-1, local_request_id="ticket")
            self.assertEqual(self.post("request_gacha_param2")[kind]["num"], 1)
            first = self.post("request_friend_gacha", **args)
            self.assertEqual(len(first["chara_array"]), size)
            self.assertEqual(self.post("request_friend_gacha", **args), first)
            self.assertEqual(self.count(item), 0)
            self.post("request_friend_gacha", **{**args, "local_request_id": "new"}, expected=2002)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 25)

    def test_stepup_requires_real_ticket_and_progresses_once(self):
        fixtures.open_pool(self.db, "stepup2", [73])
        self.grant(3)
        self.assertEqual(self.post("request_get_select_stepup_gacha")["select_step_up_gacha_id"], 2)
        self.assertEqual(self.post("request_gacha_param")["syousyu"], 1)
        args = dict(gacha_id=2, real_gacha_id=2, isUseItem=True, select_stepup=True)
        self.post("request_stepup_gacha", **{**args, "isUseItem": False}, expected=400)
        self.post("request_stepup_gacha", gacha_id=2, real_gacha_id=2, expected=400)
        first = self.post("request_stepup_gacha", local_request_id="single", **args)
        self.assertEqual(self.post("request_stepup_gacha", local_request_id="single", **args), first)
        self.post("request_stepup_gacha", **args, expected=2002)
        self.assertEqual(self.post("request_gacha_param2")["stepup"][0]["step"], 2)
        self.assertEqual(self.count(3), 0)

    def test_campaign_draws_charge_their_own_material_and_box_refills_only_when_open(self):
        for kind, group, item, price in (("gold", 16, 14, 1), ("silver", 17, 15, 1),
                                         ("wonder", 25, 17, 100)):
            fixtures.open_pool(self.db, kind, [73])
            self.grant(item, price)
            self.assertEqual(self.post("request_gacha_param2")[kind]["numExec"], 1)
            self.post("request_campaign_gacha", gacha_id=group)
            self.post("request_campaign_gacha", gacha_id=group, expected=2002)
            self.assertEqual(self.count(item), 0)
        self.post("request_box_gacha_reset", vc="63000", expected=400)
        fixtures.open_pool(self.db, "box", [73])
        self.post("request_campaign_gacha", gacha_id=32)
        self.post("request_campaign_gacha", gacha_id=32, expected=400)
        self.assertEqual(self.post("request_box_gacha_reset", vc="63000")["numRemain_"], 1)
        self.assertEqual(self.post("request_gacha_param2")["box"]["numRemain"], 1)
