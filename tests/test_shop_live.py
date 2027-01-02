"""Android 6.3 production dispatch, with isolated saves and no payment provider."""
from game.player import usable_item_count
from game import draw_pools
from database.activities import Activities
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from tests import player_fixtures
from database import core
from game import battles, gacha, server_clock, shop_limits, wallet
from client import mobage_bank, mobage_billing
from client.network_response import NETWORK_RESPONSE_ID
from tests import fixtures
from tests.test_simulated_routes import SignedRequestCase, configure_ordinary_area


class ShopLiveTests(SignedRequestCase):

    def setUp(self):
        super().setUp()
        player_fixtures.mark_tutorial_complete(self.db, "1")

    def grant(self, item, count=1):
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", item, "fixture", count, 1)

    def count(self, item):
        with core.transaction(self.db, Activities) as tx:
            return usable_item_count(tx, "1", item)

    def test_first_capture_is_free_once_per_target_not_per_login(self):
        with core.transaction(self.db, Activities) as tx:
            self.assertTrue(gacha.boss_free(tx, "1", 163))
            tx.put("1", "boss.draw.163", 1)
        with core.transaction(self.db, Activities) as tx:
            self.assertFalse(gacha.boss_free(tx, "1", 163))
            self.assertTrue(gacha.boss_free(tx, "1", 149))
            self.assertTrue(gacha.boss_free(tx, "2", 163))

    def test_unknown_offers_and_forged_receipts_never_award_anything(self):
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
        self.assertEqual(self.post("request_user_item")["user_items"], [])
        self.post("request_shop_lucky_bag_contents", bag_id=1, expected=400)

    def test_shop_catalog_and_free_receipt_match_the_original_purchase_flow(self):
        before = wallet.balance(self.db, "1")
        rows = self.post("request_mypage")["shop_items"]
        self.assertEqual(self.post("request_shop_item", item_id=-1)["shop_items"], rows)
        self.assertEqual((rows[0]["sale_item_id"], rows[0]["price"]), (5, 0))
        self.assertEqual({r["sale_item_id"]: (r["use_item_id"], r["set_num"], r["price"]) for r in rows},
                         {first + pos: (item, count, 0) for first, item in ((1, 0), (5, 1), (46, 12))
                          for pos, count in enumerate((1, 3, 5, 10))})
        for sale, sub, quantity in ((0, -1, 1), (9, -1, 1), (2, 1, 1), (2, -1, 2), (60, -1, 1)):
            self.post("create_bill_item", expected=400, sale_id=sale, quantity=quantity, sub_id=sub)
        args = dict(sale_id=2, quantity=1, sub_id=-1)
        order = self.post("create_bill_item", **args)
        self.assertEqual(order, self.post("create_bill_item", **args))
        receipt = dict(transaction_id=order["id"])
        self.post("apply_bill_item", user="2", expected=400, **receipt)
        self.post("apply_bill_gacha", expected=400, **receipt)
        mobage_bank.handle(self.db, "1", mobage_bank.CONTINUE, receipt)
        self.assertEqual(self.count(0), 0)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda action: self.post(action, **receipt),
                                    ("apply_bill_item", "apply_bill_item_unity")))
        self.assertEqual(results, [{"status": "OK"}] * 2)
        self.assertEqual(self.count(0), 3)
        mobage_bank.handle(self.db, "1", mobage_bank.CLOSE, receipt)
        canceled = dict(transaction_id=self.post("create_bill_item", **args)["id"])
        self.assertNotEqual(canceled, receipt)
        mobage_bank.handle(self.db, "1", mobage_bank.CANCEL, canceled)
        self.post("apply_bill_item", **canceled, expected=400)
        self.assertEqual(self.count(0), 3)
        self.assertEqual(wallet.balance(self.db, "1"), before)

    def test_shop_expansion_direct_order_increases_only_the_requested_capacity_once(self):
        before = wallet.balance(self.db, "1")
        for sale, storage, evo in ((20, 105, 99), (63, 155, 99), (61, 155, 100)):
            order = self.post("create_bill_item", sale_id=sale, quantity=1, sub_id=-1)
            for _ in range(2):
                self.post("apply_bill_item", transaction_id=order["id"])
            limits = self.post("request_mypage")["user_status"]
            self.assertEqual((limits["storage"], limits["evo_item_max"]), (storage, evo))
        self.assertEqual((self.count(2), self.count(37)), (0, 0))
        order = self.post("create_bill_item", sale_id=63, quantity=1, sub_id=-1)
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "capacity", shop_limits.ROOM_LIMIT - shop_limits.INITIAL_STORAGE)
        self.post("apply_bill_item", expected=400, transaction_id=order["id"])
        self.post("create_bill_item", expected=400, sale_id=20, quantity=1, sub_id=-1)
        self.assertEqual(wallet.balance(self.db, "1"), before)

    def test_weekly_bag_uses_the_displayed_contents_and_has_a_single_claim_per_week(self):
        now = server_clock.unix_seconds()
        end = server_clock.week_end(now)
        def offer():
            bag, = self.post("request_shop_lucky_bag")["m_bag_list"]
            return bag
        def order(bag, expected=0):
            return self.post("create_bill_item", sale_id=60, sub_id=bag["id"], quantity=1, expected=expected)
        with mock.patch.object(server_clock, "unix_seconds", return_value=end - 100):
            first = offer()
            # The original row clips at the purchase button on a 720px screen.
            self.assertLessEqual(len(first["name"]), 10)
            self.assertLessEqual(len(first["explanation"]), 14)
            self.assertEqual((first["price"], first["purchase_limit"], first["purchase_num"]), (0, 1, 0))
            self.assertEqual((first["start_date"], first["end_date"]), (end - 604800, end))
            rows = self.post("request_shop_lucky_bag_contents", bag_id=first["id"])["m_contents_list"]
            self.assertEqual([(r["item_type"], r["item_id"], r["item_num"]) for r in rows],
                             [(3, 0, 1), (3, 12, 1), (3, 26, 1)])
            old = order(first)
        with mock.patch.object(server_clock, "unix_seconds", return_value=end - 1):
            late = order(first)
            self.assertNotEqual(late, old)
            receipt = dict(transaction_id=old["id"])
            result = self.post("apply_bill_item", **receipt)
            self.assertEqual(offer()["purchase_num"], 1)
            order(first, expected=400)
            self.post("apply_bill_item", expected=400, transaction_id=late["id"])
        with mock.patch.object(server_clock, "unix_seconds", return_value=end):
            second = offer()
            self.assertNotEqual(first["id"], second["id"])
            order(first, expected=400)
            self.assertEqual(second["purchase_num"], 0)
            self.post("apply_bill_item", expected=400, transaction_id=late["id"])
            self.assertEqual(result, self.post("apply_bill_item", **receipt))
            # The client fetches the detail AFTER granting the three items.
            self.assertEqual(self.post("request_shop_lucky_bag_contents", bag_id=first["id"])["m_contents_list"],
                             rows)
            self.post("request_shop_lucky_bag_contents", user="2", bag_id=first["id"], expected=400)
            self.assertEqual([self.count(k) for k in (0, 12, 26)], [1, 1, 1])
            self.post("apply_bill_item", transaction_id=order(second)["id"])
            self.assertEqual([self.count(k) for k in (0, 12, 26)], [2, 2, 2])

    def test_full_destination_rejects_entire_bag_and_keeps_the_claim(self):
        bag, = self.post("request_shop_lucky_bag")["m_bag_list"]
        order = self.post("create_bill_item", sale_id=60, sub_id=bag["id"], quantity=1)
        self.grant(26, 2**31 - 1)
        self.post("apply_bill_item", transaction_id=order["id"], expected=400)
        self.assertEqual([self.count(i) for i in (0, 12, 26)], [0, 0, 2**31 - 1])
        self.assertEqual(self.post("request_shop_lucky_bag")["m_bag_list"][0]["purchase_num"], 0)

    def test_game_over_consumes_one_revival_in_paid_encounter_and_preserves_rewards(self):
        configure_ordinary_area(self.db)
        args = dict(area_id=1, cam_mode=False)
        self.post("request_battleSeq", **args, help_user_id=0)
        order = self.post("create_bill_item", sale_id=5, quantity=1, sub_id=-1)
        self.post("apply_bill_item", transaction_id=order["id"])
        self.post("request_use_item", item_id=1, num=1, expected=2002)
        self.post("request_useStamina", **args, use_stamina=1)
        self.grant(1)
        self.post("request_use_item", item_id=1, num=2, expected=2002)
        self.assertEqual(self.count(1), 2)
        before = self.post("request_mypage")["user_status"]
        self.post("request_use_item", item_id=1, num=1)
        self.assertEqual(self.count(1), 1)
        self.assertEqual(self.post("request_mypage")["user_status"], before)
        self.post("request_battle_clr", btlclr_json='{"area_id":1}')
        self.post("request_use_item", item_id=1, num=1, expected=2002)
        self.assertEqual(self.count(1), 1)

    def test_no_charge_draw_from_the_client_confirms_and_grants_only_once(self):
        fixtures.open_pool(self.db, "sengoku", [73])
        self.grant(24)
        before = wallet.balance(self.db, "1")
        panel = self.post("request_gacha_param2")["sengoku"]
        self.assertEqual((panel["nowCost"], panel["num"]), (0, 1))
        args = dict(use_item=0, gacha_id=28, num=1, app_time=0)
        # The original CreateBankTransaction body has no request id.
        with ThreadPoolExecutor(max_workers=2) as pool:
            orders = list(pool.map(lambda _: self.post("create_bill_gacha", **args), range(2)))
        self.assertEqual(orders[0], orders[1])
        receipt = dict(transaction_id=orders[0]["id"])
        self.assertEqual(self.post("request_num_stock_chara")["num"], 1)
        self.post("apply_bill_gacha", user="2", expected=400, **receipt)
        self.post("apply_bill_stepup_gacha", expected=400, **receipt)
        with self.assertRaises(LookupError):
            mobage_bank.handle(self.db, "2", mobage_bank.CONTINUE, receipt)
        mobage_bank.handle(self.db, "1", mobage_bank.CONTINUE, receipt)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.post("apply_bill_gacha", **receipt), range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual([u["char_id"] for u in results[0]["chara_array"]], [73] * 3)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 4)
        self.assertEqual(self.count(24), 1)
        self.assertEqual(wallet.balance(self.db, "1"), before)
        again = self.post("create_bill_gacha", **args)
        self.assertNotEqual(again, orders[0])
        canceled = dict(transaction_id=again["id"])
        mobage_bank.handle(self.db, "1", mobage_bank.CANCEL, canceled)
        self.post("apply_bill_gacha", expected=400, **canceled)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 4)

    def test_costume_bill_is_bound_to_the_selected_model_and_replay_cannot_undo_cancel(self):
        self.catalog[41]["costume_model_id"] = 300017
        target = dict(em_id=41, serial_no=0)
        args = dict(**target, costume_change_id=300016, payment=0)
        for changes in (dict(serial_no=1), dict(em_id=73), dict(costume_change_id=300017),
                        dict(costume_change_id=16), dict(payment=-1), dict(payment=True)):
            self.post("request_costume_change_bill", **dict(args, **changes), expected=400)
        order = self.post("request_costume_change_bill", **args)
        self.assertEqual(order, self.post("request_costume_change_bill", **args))
        receipt = dict(transaction_id=order["id"])
        params = dict(**receipt, transaction_param_1=41, transaction_param_2=0, transaction_param_3=300016)
        mobage_bank.handle(self.db, "1", mobage_bank.CONTINUE, receipt)
        self.post("request_costume_change_bill_apply", user="2", expected=400, **params)
        self.post("request_costume_change_bill_apply", **dict(params, transaction_param_3=16), expected=400)
        self.post("request_costume_change_bill_apply", **dict(params, transaction_param_2=False), expected=400)
        self.post("apply_bill_item", expected=400, **receipt)
        def current():
            return self.post("request_chara_costume_list", **target, awake=0)["costume_change_id"]
        self.assertEqual(current(), -1)
        before = wallet.balance(self.db, "1")
        self.post("request_costume_change_bill_apply", **params)
        self.assertEqual(current(), 300016)
        self.assertEqual(self.post("request_stock")["stock_array"][0]["param"]["model_id"], 16)
        self.post("request_costume_change_cancel", **target)
        self.post("request_costume_change_bill_apply", **params)
        self.assertEqual(current(), -1)
        another = self.post("request_costume_change_bill", **args)
        self.assertNotEqual(another, order)
        self.post("request_costume_change_bill_unity", transaction_id=another["id"])
        self.assertEqual(current(), 300016)
        self.assertEqual(wallet.balance(self.db, "1"), before)

    def test_no_charge_stepup_keeps_ticket_and_uses_same_guarantee_counter(self):
        fixtures.open_pool(self.db, "stepup", [73])
        self.grant(3)
        args = dict(gacha_id=1, real_gacha_id=1, isUseItem=False, select_stepup=True)
        self.post("create_bill_stepup_gacha", **dict(args, real_gacha_id=2), expected=400)
        self.post("create_bill_stepup_gacha", **dict(args, isUseItem=True), expected=400)
        for step in (1, 2, 3):
            panel = self.post("request_gacha_param2")["stepup"][0]
            self.assertEqual((panel["step"], panel["nowCost"], panel["price"]), (step - 1, 0, 0))
            self.assertEqual((panel["numRare"], panel["stepMax"], panel["nextStepMax"]),
                             (1, step == 3, step == 2))
            self.assertEqual(panel["items"], ["銅銀金"[step - 1] + "ダルマの鍵×1", "", "", "", ""])
            self.assertEqual((panel["start_date"], panel["end_date"]),
                             (server_clock.week_end() - 604800, server_clock.week_end()))
            order = self.post("create_bill_stepup_gacha", **args)
            self.assertEqual(order, self.post("create_bill_stepup_gacha", **args))
            receipt = dict(transaction_id=order["id"], select_stepup=True, real_gacha_id=1)
            mobage_bank.handle(self.db, "1", mobage_bank.CONTINUE, receipt)
            self.post("apply_bill_stepup_gacha", **dict(receipt, real_gacha_id=2), expected=400)
            result = self.post("apply_bill_stepup_gacha", **receipt)
            self.assertEqual(result, self.post("apply_bill_stepup_gacha", **receipt))
            self.assertEqual(result["gacha_result"]["chara_array"][0]["char_id"], 73)
            key, = result["item_list"]
            self.assertEqual((key["type"], key["id"], key["num"]), (0, 24 + step, 1))
            self.assertEqual(self.count(24 + step), 1)
            if step == 1:
                saved = receipt, result
        self.assertEqual(self.post("apply_bill_stepup_gacha", **saved[0]), saved[1])
        self.assertEqual([self.count(k) for k in (25, 26, 27)], [1, 1, 1])
        self.assertEqual(self.count(3), 1)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 4)
        self.assertEqual(self.post("request_gacha_param2")["stepup"][0]["step"], 0)

    def test_no_charge_draw_uses_published_pool_not_requested_size_or_currency(self):
        fixtures.open_pool(self.db, "rare", [73])
        args = dict(use_item=0, gacha_id=3, num=1, app_time=0)
        for wrong in (dict(use_item=1), dict(num=10), dict(gacha_id=True), dict(gacha_id=1),
                      dict(gacha_id=16), dict(gacha_id=5), dict(num=False), dict(app_time="0")):
            self.post("create_bill_gacha", **dict(args, **wrong), expected=400)
        order = self.post("create_bill_gacha", **args)
        revision = draw_pools.pools_for(self.db, "rare")["revision"]
        draw_pools.save_pools(self.db, "rare", [], revision, set())
        self.post("apply_bill_gacha", transaction_id=order["id"], expected=400)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 1)

    def test_expansion_consumes_only_inventory_and_enforces_saved_limits(self):
        for kind, field, key, limit, quantity in (
                (2, "storage", "capacity", shop_limits.ROOM_LIMIT, 2),
                (37, "evo_item_max", "evo_capacity", shop_limits.EVO_ITEM_LIMIT, 1)):
            self.grant(kind, quantity + 1)
            with core.transaction(self.db, Activities) as tx:
                before = shop_limits.saved_limits(tx, "1")[field]
            self.post("request_use_item", item_id=kind, num=quantity)
            with core.transaction(self.db, Activities) as tx:
                self.assertEqual(shop_limits.saved_limits(tx, "1")[field], before + quantity * (5 if kind == 2 else 1))
                tx.put("1", key, limit - before)
            self.post("request_use_item", item_id=kind, num=1, expected=2002)
            self.assertEqual(self.count(kind), 1)

    def test_recovery_is_transactional_and_full_resources_do_not_consume_items(self):
        with core.transaction(self.db, Activities) as tx:
            battles.spend(tx, "1", "stamina", 1)
            battles.spend(tx, "1", "bp", 2)
        self.grant(0, 2)
        self.grant(11, 3)
        self.grant(12)
        self.assertEqual(self.post("request_use_item", item_id=0, num=1)["now_stamina"], 15)
        self.post("request_use_item", item_id=0, num=1, expected=2002)
        self.post("request_use_item", item_id=11, num=3, expected=2002)
        self.assertEqual(self.post("request_use_item", item_id=11, num=1)["now_bp"], 2)
        self.assertEqual(self.post("request_use_item", item_id=12, num=1)["now_bp"], 3)
        self.assertEqual([self.count(k) for k in (0, 11, 12)], [1, 2, 0])

    def test_exchange_uses_live_materials_and_master_items(self):
        def offers(page):
            return self.post("request_exchange_anitama", exchange_type=page)["m_exchange_list"]
        materials, items = offers(1), offers(2)
        # 五种属性各八种普通素材，包括「木」。
        self.assertEqual({m["icon_id"] for m in materials if 5 <= m["icon_id"] <= 44}, set(range(5, 45)))
        material = next(m for m in materials if m["em_item_id"] == 1001)
        self.assertEqual(material["name"], "炎丸薬")
        item = next(m for m in items if m["em_item_id"] == 3)
        with core.transaction(self.db, Activities) as tx:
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
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=offers[1034]["em_price"] + offers[1045]["em_price"])
        for key in (1034, 1045):
            self.post("request_exchange_anitama_execute", em_id=offers[key]["em_id"])
        stock = self.post("request_evo_item_stock")["item_array"]
        self.assertCountEqual([(r["evo_item_id"], r["ctgry_id"], r["icon_id"]) for r in stock],
                              [(1034, 4, 33), (1045, 5, 42)])

    def test_parallel_exchange_cannot_spend_the_same_balance(self):
        row = self.post("request_exchange_anitama", exchange_type=2)["m_exchange_list"][0]
        with core.transaction(self.db, Activities) as tx:
            old = tx.wallet_balance("1")
            wallet.change(tx, "1", anitama=row["em_price"] - (old[1] if old else 0))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.post(
                "request_exchange_anitama_execute", em_id=row["em_id"],
                expected=(NETWORK_RESPONSE_ID.RESPONSE_OK,
                          NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_NOANITAMA)), range(2)))
        self.assertEqual(sum("new_anitama" in r for r in results), 1)
        self.assertEqual(self.count(row["em_item_id"]), 1)

    def test_medals_are_not_for_sale_even_with_a_saved_exchange_id(self):
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=500)
        before = wallet.balance(self.db, "1"), self.count(18), self.count(19)
        offers = self.post("request_exchange_anitama", exchange_type=2)["m_exchange_list"]
        self.assertFalse({18, 19} & {row["em_item_id"] for row in offers})
        for key in (2000018, 2000019):
            self.post("request_exchange_anitama_execute", em_id=key,
                      expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_INVALID)
        self.assertEqual((wallet.balance(self.db, "1"), self.count(18), self.count(19)), before)

    def test_new_save_can_exchange_a_real_expansion_or_campaign_ticket_and_consume_it(self):
        rows = {row["em_item_id"]: row for row in
                self.post("request_exchange_anitama", exchange_type=2)["m_exchange_list"]}
        self.assertTrue({2, 5, 6, 7, 11, 12, 14, 15, 17, 25, 37} <= rows.keys())
        self.assertEqual([rows[k]["icon_id"] for k in (2, 11, 12, 14, 15, 17, 25)],
                         [47, 55, 56, 57, 58, 140, 180])
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=rows[2]["em_price"] + rows[14]["em_price"])
        for key in (2, 14):
            self.post("request_exchange_anitama_execute", em_id=rows[key]["em_id"])
        self.post("request_use_item", item_id=2, num=1)
        self.assertEqual(self.post("request_mypage")["user_status"]["storage"], 105)
        fixtures.open_pool(self.db, "gold", [73])
        self.post("request_campaign_gacha", gacha_id=16)
        self.assertEqual((self.count(2), self.count(14)), (0, 0))

    def test_ticket_tabs_use_existing_balances_only_and_replay_the_grant(self):
        self.catalog[73]["star_level"] = 5
        for kind, group, item, size in (("rare", 3, 3, 1), ("rare_10", 5, 4, 11),
                                        ("sengoku", 28, 24, 3), ("sengoku10", 30, 29, 11)):
            fixtures.open_pool(self.db, kind, [73])
            self.grant(item)
            args = dict(gacha_id=group, use_item=1, num=1, app_time=-1, local_request_id="ticket")
            panel = self.post("request_gacha_param2")[kind]
            self.assertEqual(panel["num"], 1)
            if group in (3, 5):
                price = 300 if group == 3 else 3000
                self.assertEqual((panel["defCost"], panel["nowCost"]), (price, price))
            first = self.post("request_friend_gacha", **args)
            self.assertEqual(len(first["chara_array"]), size)
            self.assertEqual(self.post("request_friend_gacha", **args), first)
            self.assertEqual(self.count(item), 0)
            self.post("request_friend_gacha", **{**args, "local_request_id": "new"}, expected=2002)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 27)

    def test_rare_ten_bonus_only_restricts_the_last_pick_after_ten_misses(self):
        self.catalog[73]["star_level"] = 5
        fixtures.open_pool(self.db, "rare_10", [41, 73])
        for initial, candidates in (([41] * 10, [73]), ([73] + [41] * 9, [41, 73])):
            order = self.post("create_bill_gacha", use_item=0, gacha_id=5, num=1, app_time=0)
            with mock.patch.object(gacha.random, "choices", side_effect=[initial.copy(), candidates[:1]]) as draw:
                result = self.post("apply_bill_gacha", transaction_id=order["id"])
                self.assertEqual(self.post("apply_bill_gacha", transaction_id=order["id"]), result)
            self.assertEqual([c.args[0] for c in draw.call_args_list], [[41, 73], candidates])
            self.assertEqual([c.kwargs["k"] for c in draw.call_args_list], [10, 1])
            self.assertEqual([u["char_id"] for u in result["chara_array"]], initial + candidates[:1])
            self.assertEqual(len(result["first_flag"]), 11)
        fixtures.open_pool(self.db, "rare_10", [41])
        self.assertIsNone(self.post("request_gacha_param2")["rare_10"])
        self.post("create_bill_gacha", use_item=0, gacha_id=5, num=1, app_time=0, expected=400)

    def test_step_selector_rechecks_all_bonus_definitions_before_an_order_or_draw(self):
        fixtures.open_pool(self.db, "stepup", [73])
        self.grant(3)
        panel, = self.post("request_gacha_param2")["stepup"]
        args = {key: panel[key] for key in ("gacha_id", "real_gacha_id", "select_stepup")}
        before = self.post("request_num_stock_chara")
        with core.transaction(self.db, Activities) as tx:
            tx.connection.execute("DELETE FROM item_master WHERE item_id=27")
        self.assertEqual(self.post("request_get_select_stepup_gacha")["select_step_up_gacha_id"], 0)
        self.assertIsNone(self.post("request_gacha_param2")["stepup"])
        self.assertFalse(self.post("request_gacha_param")["campaign"]["active"])
        self.post("create_bill_stepup_gacha", **args, isUseItem=False, expected=400)
        self.post("request_stepup_gacha", **args, isUseItem=True, expected=400)
        self.assertEqual(self.post("request_num_stock_chara"), before)
        self.assertEqual((self.count(3), self.count(25)), (1, 0))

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
        self.assertEqual(self.post("request_gacha_param2")["stepup"][0]["step"], 1)
        self.assertEqual(self.count(3), 0)
        self.assertEqual(first["item_list"][0]["id"], 25)
        self.assertEqual(self.count(25), 1)

    def test_campaign_draws_charge_their_own_material_and_box_refills_only_when_open(self):
        self.catalog[73]["name"] = self.catalog[73]["param"]["em_name"] = "武将＋"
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
