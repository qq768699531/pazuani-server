"""Published ordinary-battle helper settlement and notice requests."""

from game import counters
from database.activities import Activities
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from tests import inventory_fixtures, player_fixtures
from database import accounts, core
import database.core
from game import character_definitions, character_inventory
from tests.fixtures import publish_campaign
from tests.test_simulated_routes import SignedRequestCase


class SupportLiveTests(SignedRequestCase):
    start = dict(cam_mode=False, area_id=17)
    clear = dict(btlclr_json='{"area_id":17}', b_survival=0, b_sugoroku=0, sugoroku_id=0,
                 puzzle_mission_clear_num=0, medal_boost_rate=1.0)
    bonus = dict(myId=1, tgtId=2, isFriend=True, point=10)

    def setUp(self):
        super().setUp()
        for user in ("1", "2"):
            player_fixtures.mark_tutorial_complete(self.db, user)
        row = dict(stage_id=12, stage_name="Stage", adv_part_id=0, area_id=17, area_name="First",
                   requires=[], area_consumption=1, money=3, exp=1, bg_id=3, bgm_id=1,
                   boss_bgm_id=2, game_time=60, enemies=[dict(chara_id=73, lv=2)])
        publish_campaign(self.db, [row])
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)

    def finish(self, user="1", helper=2):
        self.post("request_battleSeq", user, **self.start, help_user_id=helper)
        self.post("request_useStamina", user, **self.start, use_stamina=-1)
        return self.post("request_battle_clr", user, **self.clear)

    def test_ordinary_battle_pays_both_and_only_lender_receives_a_notice(self):
        row, = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        self.assertEqual((row["point"], row["wanderer"]), (10, False))
        self.post("request_battle_compo", help=2, discovery=73, big_boss=False)
        result = self.finish()
        receipt = self.post("request_support_bonus", **self.bonus)
        self.assertEqual(self.post("request_battle_clr", **self.clear), result)
        self.post("request_support_bonus", **self.bonus, expected=400)
        self.assertEqual(receipt, dict(friend_p_add=10, friend_p_new=10, friend_p_max=99999))
        empty = dict(friendNum=0, wandererNum=0, getPoint=0, nowPoint=10, gachaPoint=90)
        self.assertEqual(self.post("request_support_notice"), empty)
        self.assertEqual(self.post("request_support_notice", "2"), dict(empty, friendNum=1, getPoint=10))
        self.assertEqual(self.post("request_support_notice", "2"), empty)

    def add_player(self, number, day=1, *, complete=True):
        user = str(number)
        character_inventory.acquire_starter(self.db, user, 2, 89, self.catalog)
        if complete:
            player_fixtures.mark_tutorial_complete(self.db, user)
        with core.transaction(self.db, Activities) as tx:
            accounts.ensure_account(tx, number)
            counters.put(tx, user, "login.last", day * 86400)

    def test_real_wanderer_battle_payment_refresh_and_friend_request(self):
        self.add_player(3)
        self.post("request_invite_code", "3")
        self.post("request_battle_compo", help=3, discovery=0, big_boss=False, http=409)
        rows = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        self.assertEqual([(r["param"]["friend_id"], r["wanderer"], r["point"]) for r in rows],
                         [(2, False, 10), (3, True, 5)])
        self.assertEqual(self.post("request_battle_compo", help=3, discovery=0,
                                   big_boss=False)["equip_array"][5]["char_id"], 89)
        self.finish(helper=3)
        for number in (4, 5, 6):
            self.add_player(number, day=2)
        refreshed = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        self.assertEqual({r["param"]["friend_id"] for r in refreshed}, {2, 4, 5, 6})
        self.post("request_battle_compo", help=3, discovery=0, big_boss=False, http=409)
        bonus = dict(myId=1, tgtId=3, isFriend=False, point=5)
        self.post("request_support_bonus", **dict(bonus, isFriend=True), expected=400)
        self.assertEqual(self.post("request_support_bonus", **bonus)["friend_p_add"], 5)
        self.post("request_support_bonus", **bonus, expected=400)
        self.assertEqual(self.post("request_support_notice", "3")["wandererNum"], 1)
        self.post("request_request_friend", tgt_id=3)
        self.post("request_approval_friend", "3", tgt_id=1)
        rows = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        member, = [r for r in rows if r["param"]["friend_id"] == 3]
        self.assertFalse(member["wanderer"])
        self.assertEqual(member["point"], 0)

    def test_real_wanderers_exclude_ineligible_players_and_fill_open_slots(self):
        for number in (1, 2):
            with core.transaction(self.db, Activities) as tx:
                accounts.ensure_account(tx, number)
        self.add_player(3)
        self.add_player(4, complete=False)
        self.add_player(5)
        with core.transaction(self.db, Activities) as tx:
            accounts.schedule_deletion(tx.connection, "5", 2000000000)
        catalog = character_definitions.load(self.db)
        self.catalog.update({key: catalog[key] for key in (1, 5, 9, 13, 17)})
        inventory_fixtures.initialize_helpers(self.db, self.catalog)
        rows = self.post("request_battle_friend_list", big_boss=True)["drawList"]
        self.assertEqual([r["param"]["equip"]["char_id"] for r in rows], [73, 89, 1, 5])
        self.assertTrue(all(r["point"] == 0 for r in rows))
        self.assertEqual([r["friend_id"] for r in self.post("request_stock_friend")["friends"]], [2])
        with core.transaction(self.db, Activities) as tx:
            accounts.schedule_deletion(tx.connection, "3", 2000000000)
        self.post("request_battle_compo", help=3, discovery=0, big_boss=True, http=409)

    def test_points_recover_hourly_and_cannot_be_reused_by_immediate_replay(self):
        def candidate():
            row, = self.post("request_battle_friend_list", big_boss=False)["drawList"]
            return row["point"], row["useCount"], row["use_timer"]

        with patch("game.server_clock.unix_seconds", return_value=1800000000) as clock:
            self.finish()
            self.post("request_support_bonus", **self.bonus)
            self.assertEqual(candidate(), (0, 1, 36000))
            self.assertEqual(self.post("request_stock_friend")["friendUseList"], [2])
            self.finish()
            self.post("request_support_bonus", **self.bonus, expected=400)
            response = self.post("request_support_bonus", **dict(self.bonus, point=0))
            self.assertEqual(response["friend_p_add"], 0)
            clock.return_value += 3599
            self.assertEqual(candidate(), (0, 1, 32401))
            clock.return_value += 1
            self.assertEqual(candidate(), (1, 1, 32400))
            self.finish()
            response = self.post("request_support_bonus", **dict(self.bonus, point=1))
            self.assertEqual(response["friend_p_new"], 11)
            clock.return_value += 36000
            self.assertEqual(candidate(), (10, 0, 0))
            self.assertEqual(self.post("request_stock_friend")["friendUseList"], [])
            notice = self.post("request_support_notice", "2")
            self.assertEqual((notice["friendNum"], notice["getPoint"]), (1, 11))

    def test_invalid_helper_identity_role_amount_and_premature_claims_never_pay(self):
        def claim(**changes):
            self.post("request_support_bonus", **dict(self.bonus, **changes), expected=400)

        claim()
        self.post("request_battleSeq", **self.start, help_user_id=1, expected=400)
        self.post("request_battleSeq", **self.start, help_user_id=2)
        claim()
        self.post("request_useStamina", **self.start, use_stamina=-1)
        claim()
        self.post("request_battle_clr", **self.clear)
        for changes in (dict(myId=2), dict(myId=True), dict(tgtId=1), dict(tgtId=987654),
                        dict(isFriend=False), dict(isFriend=1), dict(point=50), dict(point=True)):
            claim(**changes)
        self.post("request_support_bonus", tgtId=2, expected=400)
        self.assertEqual(self.post("request_support_notice", "2")["getPoint"], 0)
        self.assertEqual(self.post("request_support_bonus", **self.bonus)["friend_p_add"], 10)
        claim()
        self.finish(helper=0)
        claim(point=0)
        self.assertEqual(self.post("request_support_notice", "2")["getPoint"], 10)

    def test_deleted_friend_cannot_receive_a_pending_payment(self):
        self.finish()
        self.post("request_delete_friend", tgt_id=2)
        self.post("request_support_bonus", **self.bonus, expected=400)
        self.assertEqual(self.post("request_support_notice", "2")["nowPoint"], 0)

    def test_registered_wanderer_has_separate_points_and_notice_category(self):
        self.catalog[1] = character_definitions.load(self.db)[1]
        inventory_fixtures.initialize_helpers(self.db, self.catalog)
        rows = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        wanderer, = [row for row in rows if row["wanderer"]]
        self.assertEqual(wanderer["point"], 5)
        helper = wanderer["param"]["friend_id"]
        self.finish(helper=helper)
        self.post("request_support_bonus", **dict(self.bonus, tgtId=helper), expected=400)
        receipt = self.post("request_support_bonus", myId=1, tgtId=helper, isFriend=False, point=5)
        self.assertEqual(receipt["friend_p_add"], 5)
        self.assertEqual(self.post("request_support_notice", "helper-01"),
                         dict(getPoint=5, nowPoint=5, friendNum=0, wandererNum=1, gachaPoint=95))
        self.assertEqual(self.post("request_support_notice")["getPoint"], 0)

    def test_caps_are_independent_and_only_actual_credit_is_notified(self):
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "friend", 99999)
            tx.put("2", "friend", 99996)
        self.finish()
        receipt = self.post("request_support_bonus", **self.bonus)
        self.assertEqual(receipt, dict(friend_p_add=0, friend_p_new=99999, friend_p_max=99999))
        self.assertEqual(self.post("request_support_notice", "2"),
                         dict(getPoint=3, nowPoint=99999, friendNum=1, wandererNum=0, gachaPoint=0))

    def simultaneous(self, *requests):
        barrier = threading.Barrier(len(requests))

        def run(action, user, payload):
            barrier.wait(5)
            return self.post(action, user, **payload)

        with ThreadPoolExecutor(max_workers=len(requests)) as pool:
            jobs = [pool.submit(run, *request) for request in requests]
            return [job.result() for job in jobs]

    def test_friends_refresh_helper_lists_together(self):
        # 两个玩家都完成预览后再首次写入，覆盖空索引上的并发插入。
        ready = threading.Barrier(2, timeout=5)
        put = Activities.put

        def save(tx, user, key, value):
            if key == "support.listed":
                ready.wait()
            return put(tx, user, key, value)

        with patch.object(Activities, "put", save):
            first, second = self.simultaneous(
                ("request_battle_friend_list", "1", dict(big_boss=False)),
                ("request_battle_friend_list", "2", dict(big_boss=False)))
        with core.transaction(self.db, Activities) as tx:
            for user in ("1", "2"):
                self.assertGreater(tx.value(user, "support.listed"), 0)
        for view, peer in ((first, 2), (second, 1)):
            row, = view["drawList"]
            self.assertEqual((row["param"]["friend_id"], row["point"], row["wanderer"]), (peer, 10, False))
            self.assertGreater(row["param"]["equip"]["char_id"], 0)

    def test_reciprocal_first_wanderer_lists_do_not_lock_the_other_save(self):
        self.add_player(3)
        self.add_player(4)
        ready = threading.Barrier(2, timeout=5)
        original = Activities.wanderers

        def candidates(tx, user, linked):
            result = original(tx, user, linked)
            ready.wait()
            return result

        with patch.object(Activities, "wanderers", candidates):
            first, second = self.simultaneous(
                ("request_battle_friend_list", "3", dict(big_boss=False)),
                ("request_battle_friend_list", "4", dict(big_boss=False)))
        self.assertEqual(first["drawList"][0]["param"]["friend_id"], 4)
        self.assertEqual(second["drawList"][0]["param"]["friend_id"], 3)

    def test_refresh_during_support_payment_keeps_the_credit_and_notice(self):
        self.finish()
        claim, listing = self.simultaneous(
            ("request_support_bonus", "1", self.bonus),
            ("request_battle_friend_list", "1", dict(big_boss=False)))
        self.assertEqual(claim["friend_p_add"], 10)
        self.assertIn(listing["drawList"][0]["point"], (0, 10))
        self.assertEqual(self.post("request_battle_friend_list", big_boss=False)["drawList"][0]["point"], 0)
        self.assertEqual(self.post("request_support_notice", "2")["getPoint"], 10)

    def test_concurrent_claim_and_notice_each_consume_one_batch(self):
        self.finish()
        claim = ("request_support_bonus", "1", dict(self.bonus, expected=(0, 400)))
        results = self.simultaneous(claim, claim)
        self.assertEqual([r["friend_p_add"] for r in results if r and "friend_p_add" in r], [10])
        notice = ("request_support_notice", "2", {})
        results = self.simultaneous(notice, notice)
        self.assertCountEqual([(r["friendNum"], r["getPoint"], r["nowPoint"]) for r in results],
                              [(1, 10, 10), (0, 0, 10)])

    def test_independent_solo_battles_can_start_charge_and_clear_together(self):
        def both(action, payload):
            return self.simultaneous((action, "1", payload), (action, "2", payload))

        first, second = both("request_battleSeq", dict(self.start, help_user_id=-1))
        self.assertNotEqual(first["return_key"], second["return_key"])
        both("request_useStamina", dict(self.start, use_stamina=-1))
        outcomes = both("request_battle_clr", self.clear)
        self.assertEqual([result["clr_num"] for result in outcomes], [1, 1])

    def test_reciprocal_support_can_start_resume_and_settle_concurrently(self):
        teams = self.simultaneous(("request_battle_compo", "1", dict(help=2, discovery=73, big_boss=False)),
                                  ("request_battle_compo", "2", dict(help=1, discovery=73, big_boss=False)))
        self.assertEqual([team["equip_array"][5]["char_id"] for team in teams], [73, 41])
        sequences = self.simultaneous(("request_battleSeq", "1", dict(self.start, help_user_id=2)),
                                      ("request_battleSeq", "2", dict(self.start, help_user_id=1)))
        for user, sequence in zip(("1", "2"), sequences):
            self.post("request_useStamina", user, **self.start, use_stamina=-1)
            self.assertTrue(self.post("request_battle_return_check", user, return_key=sequence["return_key"])["battle"])
            self.post("request_battle_clr", user, **self.clear)
            self.assertFalse(self.post("request_battle_return_check", user, return_key=sequence["return_key"])["battle"])
        results = self.simultaneous(("request_support_bonus", "1", self.bonus),
                                    ("request_support_bonus", "2", dict(self.bonus, myId=2, tgtId=1)))
        self.assertCountEqual([r["friend_p_new"] for r in results], [10, 20])
        for user in ("1", "2"):
            self.assertEqual(self.post("request_support_notice", user),
                             dict(friendNum=1, wandererNum=0, getPoint=10, nowPoint=20, gachaPoint=80))

    def test_notice_rollback_preserves_the_batch_and_retry_does_not_recredit(self):
        self.finish()
        self.post("request_support_bonus", **self.bonus)
        with patch.object(counters, "add", side_effect=database.core.StorageError("interrupted")):
            self.post("request_support_notice", "2", http=500)
        self.assertEqual(self.post("request_support_notice", "2")["getPoint"], 10)
        self.assertEqual(self.post("request_support_notice", "2")["nowPoint"], 10)

    def test_displayed_points_remain_valid_if_the_clock_crosses_an_hour_before_battle(self):
        with patch("game.server_clock.unix_seconds", return_value=1800000000) as clock:
            self.finish()
            self.post("request_support_bonus", **self.bonus)
            clock.return_value += 7199
            candidate, = self.post("request_battle_friend_list", big_boss=False)["drawList"]
            self.assertEqual(candidate["point"], 1)
            clock.return_value += 2
            self.finish()
            receipt = self.post("request_support_bonus", **dict(self.bonus, point=candidate["point"]))
            self.assertEqual(receipt["friend_p_add"], 1)

    def test_early_second_sequence_does_not_pay_the_same_helper_twice(self):
        self.finish()
        self.post("request_battleSeq", **self.start, help_user_id=2)
        self.assertEqual(self.post("request_support_bonus", **self.bonus)["friend_p_add"], 10)
        self.post("request_useStamina", **self.start, use_stamina=-1)
        self.post("request_battle_clr", **self.clear)
        self.assertEqual(self.post("request_support_bonus", **self.bonus)["friend_p_add"], 0)
        self.assertEqual(self.post("request_support_notice", "2")["nowPoint"], 10)

    def test_failed_lender_notification_rolls_back_both_balances_cooldown_and_receipt(self):
        self.finish()
        original = counters.add

        def fail_after_credit(tx, user, key, *args, **kwargs):
            if key == "support_pending":
                raise database.core.StorageError("interrupted")
            return original(tx, user, key, *args, **kwargs)

        with patch.object(counters, "add", fail_after_credit):
            self.post("request_support_bonus", **self.bonus, http=500)
        for user in ("1", "2"):
            self.assertEqual(self.post("request_support_notice", user)["nowPoint"], 0)
        self.assertEqual(self.post("request_stock_friend")["friendUseList"], [])
        self.assertEqual(self.post("request_support_bonus", **self.bonus)["friend_p_add"], 10)
