"""Published ordinary-battle helper settlement and notice requests."""

import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import database.activities
import database.core
import database.player
from game import character_definitions, character_inventory
from tests.fixtures import publish_campaign
from tests.test_simulated_routes import SignedRequestCase


class SupportLiveTests(SignedRequestCase):
    placeholder_defaults = False
    start = dict(cam_mode=False, area_id=17)
    clear = dict(btlclr_json='{"area_id":17}', b_survival=0, b_sugoroku=0, sugoroku_id=0,
                 puzzle_mission_clear_num=0, medal_boost_rate=1.0)
    bonus = dict(myId=1, tgtId=2, isFriend=True, point=10)

    def setUp(self):
        super().setUp()
        for user in ("1", "2"):
            database.player.mark_tutorial_complete(self.db, user)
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
        character_inventory.initialize_helpers(self.db, self.catalog)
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
        with database.activities.transaction(self.db) as tx:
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
        put = database.activities.Activities.put

        def save(tx, user, key, value):
            if key == "support.listed":
                ready.wait()
            return put(tx, user, key, value)

        with patch.object(database.activities.Activities, "put", save):
            first, second = self.simultaneous(
                ("request_battle_friend_list", "1", dict(big_boss=False)),
                ("request_battle_friend_list", "2", dict(big_boss=False)))
        with database.activities.transaction(self.db) as tx:
            for user in ("1", "2"):
                self.assertGreater(tx.value(user, "support.listed"), 0)
        for view, peer in ((first, 2), (second, 1)):
            row, = view["drawList"]
            self.assertEqual((row["param"]["friend_id"], row["point"], row["wanderer"]), (peer, 10, False))
            self.assertGreater(row["param"]["equip"]["char_id"], 0)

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
        with patch.object(database.activities.Activities, "add", side_effect=database.core.StorageError("interrupted")):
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
        original = database.activities.Activities.add

        def fail_after_credit(tx, user, key, *args, **kwargs):
            if key == "support_pending":
                raise database.core.StorageError("interrupted")
            return original(tx, user, key, *args, **kwargs)

        with patch.object(database.activities.Activities, "add", fail_after_credit):
            self.post("request_support_bonus", **self.bonus, http=500)
        for user in ("1", "2"):
            self.assertEqual(self.post("request_support_notice", user)["nowPoint"], 0)
        self.assertEqual(self.post("request_stock_friend")["friendUseList"], [])
        self.assertEqual(self.post("request_support_bonus", **self.bonus)["friend_p_add"], 10)
