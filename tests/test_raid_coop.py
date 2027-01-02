"""Signed raid requests from a finder and an assisting friend."""

from game.player import usable_item_count
from database.inventory import InventoryTransaction
from database.activities import Activities
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event, current_thread
from unittest.mock import patch

from tests import player_fixtures
from database import core
from game import missions, raids
from tests.test_simulated_routes import SignedRequestCase


class CooperativeRaid(SignedRequestCase):
    def setUp(self):
        super().setUp()
        for user in ("1", "2"):
            player_fixtures.mark_tutorial_complete(self.db, user)
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        self.summon_raid()
        self.boss, = self.post("request_bigboss_list", page_no=1)["bossList"]
        self.target = dict(uid=self.boss["uniqueID"], finder_id=self.boss["finderID"], lv=self.boss["lv"])
        self.post("request_bigboss_help", uid=self.target["uid"])

    def start(self, user):
        return self.post("request_bigboss_battleSeq", user, **self.target, use_bp=1, helper_id=-1)

    def test_five_days_without_using_a_ticket_resets_level_not_serial(self):
        self.start("1")
        self.post("request_bigboss_result", damage=500)
        with core.read(self.db, Activities) as tx:
            found = tx.snapshot("1", "raid")["boss"]["currentTime"]
        with patch("game.server_clock.unix_seconds", return_value=found + 5*86400 - 1):
            self.summon_raid()
            second, = self.post("request_bigboss_list", page_no=1)["bossList"]
            self.assertEqual(second["lv"], 2)
        with patch("game.server_clock.unix_seconds", return_value=second["currentTime"] + 5*86400):
            self.post("request_bigboss_top")
            self.summon_raid()
            reset, = self.post("request_bigboss_list", page_no=1)["bossList"]
            self.assertEqual(reset["lv"], 1)
            self.assertNotEqual(reset["uniqueID"], self.boss["uniqueID"])

    def test_raid_mail_explains_combined_rewards_even_after_claim(self):
        before = self.balances()["1"][0]
        self.post("request_bigboss_ready", **self.target)
        self.post("request_bigboss_battleSeq", **self.target, use_bp=3, helper_id=-1)
        self.post("request_useBp")
        result = self.post("request_bigboss_result", damage=500)
        self.assertEqual(self.post("request_bigboss_result", damage=500), result)
        self.assertEqual(self.balances()["1"][0], before + result["ryo"])
        letters = self.post("request_mail_list", page=1)["mailList"]
        self.assertEqual(len(letters), 3)
        keys = {row["subject"]: row["uid"] for row in letters}
        notice = self.post("request_mail_open", uid=keys["妖魔討伐参加報酬"])
        self.assertEqual(notice["money"], 0)
        self.assertIn("285pt", notice["mail"]["body"])
        self.assertEqual(self.post("request_mail_all_open")["money"], 1000)
        self.assertEqual(self.post("request_mail_all_open")["money"], 0)
        for subject in ("妖魔討伐ポイント報酬", "妖魔討伐撃破報酬"):
            reopened = self.post("request_mail_open", uid=keys[subject])
            self.assertEqual(reopened["money"], 0)
            self.assertIn("500両", reopened["mail"]["body"])
        self.assertEqual(self.balances()["1"][0], before + result["ryo"] + 1000)
        self.assertEqual(self.post("request_bigboss_top")["point"], 285)

    def test_escape_repeats_level_then_kills_reach_cap_with_distinct_receipts(self):
        with patch("game.server_clock.unix_seconds", return_value=self.boss["escapeTime"]):
            self.summon_raid()
            boss, = self.post("request_bigboss_list", page_no=1)["bossList"]
        self.assertEqual(boss["lv"], 1)
        self.assertNotEqual(boss["uniqueID"], self.target["uid"])
        with core.transaction(self.db, Activities) as tx:
            raid = tx.snapshot("1", "raid")
            raid["boss"].update(lv=199, hp=0)
            tx.store("1", "raid", raid)
            before = tx.value("1", "friend")
        self.summon_raid()
        boss, = self.post("request_bigboss_list", page_no=1)["bossList"]
        self.assertEqual((boss["lv"], boss["hp"]), (200, 13544000))
        self.target.update(uid=boss["uniqueID"], lv=200)
        self.start("1")
        result = self.post("request_bigboss_result", damage=20000000)
        self.assertEqual((result["ryo"], result["exp"], result["findPoint"], result["damagePoint"]),
                         (1000, 600, 1100, 10000))
        self.assertEqual(result, self.post("request_bigboss_result", damage=20000000))
        with core.transaction(self.db, Activities) as tx:
            self.assertEqual(tx.value("1", "friend"), before + 50)
        from database.mail import mail_details
        with core.read(self.db) as reader:
            self.assertEqual(sum(row[6] == 500 for row in mail_details(reader, "1")), 1)
        self.summon_raid()
        other, = self.post("request_bigboss_list", page_no=1)["bossList"]
        self.assertEqual(other["lv"], 200)
        self.assertNotEqual(boss["uniqueID"], other["uniqueID"])

    def test_removed_contributor_does_not_block_final_hit(self):
        self.start("2")
        self.post("request_bigboss_result", "2", damage=490)
        self.start("2")
        self.start("1")
        self.assertTrue(player_fixtures.delete_save(self.db, "2"))
        final = self.post("request_bigboss_result", damage=30)
        self.assertEqual((final["bossParam"]["hp"], final["damagePoint"], final["findPoint"]), (0, 1, 10))
        self.assertEqual(self.post("request_bigboss_result", damage=30), final)
        self.assertEqual(self.post("request_bigboss_top")["point"], 11)
        with core.transaction(self.db, Activities) as tx:
            self.assertFalse(tx.save_exists("2"))
            self.assertEqual(tx.snapshot("1", "raid")["fighting"], {})
            self.assertEqual(usable_item_count(tx, "1", 18), 11)

    def test_removed_fighter_does_not_block_summoning_after_escape(self):
        self.start("2")
        self.assertTrue(player_fixtures.delete_save(self.db, "2"))
        with patch("game.server_clock.unix_seconds", return_value=self.boss["escapeTime"]):
            self.summon_raid()
            current = self.post("request_bigboss_list", page_no=1)["bossList"][0]
            self.assertNotEqual(current["uniqueID"], self.target["uid"])
            with core.transaction(self.db, Activities) as tx:
                self.assertFalse(tx.save_exists("2"))
                self.assertEqual(usable_item_count(tx, "1", 10), 0)

    def balances(self):
        with core.transaction(self.db, Activities) as tx:
            return {user: (tx.wallet_balance(user)[0], tx.commander_experience(user), usable_item_count(tx, user, 18))
                    for user in ("1", "2")}

    def test_finder_closes_support_while_friend_borrows_finder_for_the_same_boss(self):
        def choose(user):
            ready = self.post("request_bigboss_ready", user, **self.target)
            ally, = self.post("request_battle_friend_list", user, big_boss=True)["drawList"]
            choice = dict(use_bp=ready["bpRates"][0]["point"], helper_id=ally["param"]["friend_id"])
            receipt = dict(myId=int(ready["userID"]), tgtId=choice["helper_id"],
                           point=ally["point"], isFriend=not ally["wanderer"])
            return choice, receipt

        # Actual 6.3.0 pair.
        first, receipt = choose("1")
        seq = self.post("request_bigboss_battleSeq", **self.target, **first)["seq"]
        self.post("request_useBp")
        self.post("request_bigboss_result", damage=198, medal_boost_rate=seq["medal_boost_rate"])
        self.post("request_mypage")
        second, _ = choose("2")

        # Pause the finder's support confirmation after locking its own save.
        # Let the joining friend reach its first attempt to read that same save.
        finder_locked, borrowing = Event(), Event()
        lock = InventoryTransaction.save_exists
        joining = current_thread()

        def synchronize(tx, user):
            if current_thread() is joining and user == "1":
                borrowing.set()
            value = lock(tx, user)
            if current_thread() is not joining and user == "1":
                finder_locked.set()
                self.assertTrue(borrowing.wait(10))
            return value

        with patch.object(InventoryTransaction, "save_exists", synchronize):
            with ThreadPoolExecutor(max_workers=1) as pool:
                confirm = pool.submit(self.post, "request_support_bonus", **receipt)
                self.assertTrue(finder_locked.wait(10))
                assist = self.post("request_bigboss_battleSeq", "2", **self.target, **second)
                self.assertEqual(confirm.result()["friend_p_add"], 0)
        self.post("request_useBp", "2")
        final = self.post("request_bigboss_result", "2", damage=1021,
                          medal_boost_rate=assist["seq"]["medal_boost_rate"])
        self.assertEqual(final["resultType"], 1)
        self.assertEqual([row[2] for row in self.balances().values()], [30, 31])

    def test_finder_already_credited_when_second_attack_arrives_after_friend_kill(self):
        # 6.3.0 two-device run, including the finder's first nonlethal report.
        def enter(user, cost, remaining):
            ready = self.post("request_bigboss_ready", user, **self.target)
            boss = ready["bossParam"]
            self.assertEqual((boss["hp"], boss["hpMax"]), (remaining, 500))
            ally, = self.post("request_battle_friend_list", user, big_boss=True)["drawList"]
            seq = self.post("request_bigboss_battleSeq", user, **self.target, use_bp=cost,
                            helper_id=ally["param"]["friend_id"])["seq"]
            param = seq["battle_sequence"][0]["slot_array"][0]["param"]
            self.assertEqual((param["em_hpnow"], param["em_hpmini"]), (remaining, 500))
            self.post("request_useBp", user)

        before = self.balances()
        enter("1", 1, 500)
        self.post("request_bigboss_result", damage=296, medal_boost_rate=1.0)
        self.assertEqual(self.balances()["1"][2], 0)
        enter("1", 1, 204)
        enter("2", 3, 204)
        kill = dict(damage=4424, medal_boost_rate=1.0)
        final = self.post("request_bigboss_result", "2", **kill)
        self.assertEqual((final["resultType"], final["damagePoint"]), (1, 113))
        settled = self.balances()
        for user, money, xp, points in (("1", 25, 5, 40), ("2", 100, 20, 113)):
            self.assertEqual(settled[user], (before[user][0] + money, before[user][1] + xp, points))
        self.assertEqual(self.post("request_bigboss_result", "2", **kill), final)
        late = self.post("request_bigboss_result", damage=337, medal_boost_rate=1.0)
        self.assertEqual((late["resultType"], late["beforeTotalPoint"], late["damagePoint"],
                          late["findPoint"], late["ryo"], late["exp"]), (1, 40, 0, 0, 0, 0))
        self.assertEqual(self.balances(), settled)
        for user in ("1", "2"):
            self.assertEqual(self.post("request_bigboss_top", user)["point"], settled[user][2])

    def test_only_defeat_credits_each_contributor_including_offline_finder(self):
        before = self.balances()
        for damage in (201, 199):
            self.start("1")
            first = self.post("request_bigboss_result", "1", damage=damage)
            self.assertEqual((first["ryo"], first["exp"], first["findPoint"], first["damagePoint"]),
                             (25, 5, 0, 0))
        self.assertEqual(self.post("request_bigboss_top", "1")["point"], 0)
        self.assertEqual(self.balances()["1"], (before["1"][0]+50, before["1"][1]+10, 0))
        self.start("2")
        last = self.post("request_bigboss_result", "2", damage=500)
        self.assertEqual((last["ryo"], last["exp"], last["findPoint"], last["damagePoint"]),
                         (100, 20, 0, 10))
        after = self.balances()
        # Round each attack independently. 21 + 20 + 10 finder points crosses 50.
        self.assertEqual(after["1"], (before["1"][0]+50, before["1"][1]+10, 51))
        self.assertEqual(after["2"], (before["2"][0]+100, before["2"][1]+20, 10))
        self.assertEqual(self.post("request_bigboss_result", "1", damage=199), first)
        self.assertEqual(self.post("request_bigboss_result", "2", damage=500), last)
        self.assertEqual(self.post("request_bigboss_top", "1", session_id="return")["point"], 51)
        self.assertEqual(self.post("request_bigboss_top", "2")["point"], 10)
        self.assertEqual(self.balances(), after)

    def test_escape_keeps_individual_battle_income_only(self):
        self.start("2")
        before = self.balances()["2"]
        self.post("request_bigboss_result", "2", damage=100)
        with patch("game.server_clock.unix_seconds", return_value=self.boss["escapeTime"]):
            self.post("request_bigboss_list", "1")
            self.assertEqual(self.post("request_bigboss_top", "2")["point"], 0)
            self.assertEqual(self.balances()["2"], (before[0]+25, before[1]+5, 0))

    def test_contributor_can_be_fighting_another_boss_when_awarded(self):
        self.start("2")
        self.post("request_bigboss_result", "2", damage=100)
        self.summon_raid("2")
        own = self.post("request_bigboss_list", "2", page_no=1)["bossList"][0]
        active = self.post("request_bigboss_battleSeq", "2", uid=own["uniqueID"],
                           finder_id=own["finderID"], lv=own["lv"], use_bp=1, helper_id=-1)
        self.start("1")
        self.post("request_bigboss_result", "1", damage=400)
        self.assertTrue(self.post("request_battle_return_check", "2",
                                  return_key=active["seq"]["return_key"])["bigboss"])
        self.assertEqual(self.balances()["2"][2], 10)
        result = self.post("request_bigboss_result", "2", damage=500)
        self.assertEqual((result["beforeTotalPoint"], result["damagePoint"], result["findPoint"],
                          result["ryo"]), (10, 50, 10, 100))
        self.assertEqual(self.balances()["2"][2], 70)

    def test_uninvolved_finder_and_late_attacker_do_not_receive_credit(self):
        self.start("1")
        self.start("2")
        before = self.balances()
        self.post("request_bigboss_result", "2", damage=500)
        late = self.post("request_bigboss_result", "1", damage=500)
        self.assertEqual((late["resultType"], late["ryo"], late["exp"], late["damagePoint"], late["findPoint"]),
                         (1, 0, 0, 0, 0))
        report = dict.fromkeys((key for key, _, _ in missions.GOALS), 1)
        self.post("request_mission_update_battle_param", "1", **report, defeat_enemy_array=[])
        self.assertEqual(self.post("request_bigboss_result", "1", damage=500), late)
        self.assertEqual(self.balances()["1"], before["1"])
        self.assertEqual(self.balances()["2"][2], 50)

    def test_simultaneous_retries_of_last_attack_have_one_receipt(self):
        self.start("1")
        self.post("request_bigboss_result", "1", damage=200)
        self.start("2")
        ready = Barrier(2, timeout=10)

        def finish(session):
            ready.wait()
            return self.post("request_bigboss_result", "2", session_id=session, damage=300)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(finish, ("original", "retry"))
        self.assertEqual(first, second)
        self.assertEqual(first["resultType"], 1)
        history = self.post("request_bigboss_history", **self.target, page_no=1)["historys"]
        self.assertEqual([(h["user_id"], h["attackNum"], h["attackTotalValue"]) for h in history],
                         [(2, 1, 300), (1, 1, 200)])
        for row in history:
            self.assertEqual(self.post("request_bigboss_top", str(row["user_id"]))["point"], row["point"])

    def test_final_awards_roll_back_together_and_retry_once(self):
        self.start("1")
        self.post("request_bigboss_result", "1", damage=200)
        key = self.start("2")["seq"]["return_key"]
        before = self.balances()
        paid = []
        grant = raids.give_medals

        def fail_second(tx, user, kind, amount):
            paid.append(user)
            if len(paid) == 2:
                raise LookupError("second participant cannot receive medals")
            grant(tx, user, kind, amount)

        with patch("game.raids.give_medals", side_effect=fail_second):
            self.post("request_bigboss_result", "2", damage=300, expected=400)
        self.assertCountEqual(paid, ["1", "2"])
        self.assertEqual(self.balances(), before)
        self.assertTrue(self.post("request_battle_return_check", "2", return_key=key)["bigboss"])
        history = self.post("request_bigboss_history", **self.target, page_no=1)
        self.assertEqual(history["bossParam"]["hp"], 300)
        self.assertEqual(len(history["historys"]), 1)
        result = self.post("request_bigboss_result", "2", damage=300)
        after = self.balances()
        for user in after:
            self.assertGreater(after[user][2], before[user][2])
        self.assertEqual(self.post("request_bigboss_result", "2", damage=300), result)
        self.assertEqual(self.balances(), after)

    def test_return_check_during_defeat_does_not_block_settlement(self):
        self.start("1")
        key = self.start("2")["seq"]["return_key"]
        resume_read = Event()
        settling = Event()
        snapshot = Activities.snapshot
        settle = raids._settle

        # Pause the real reader between the attack and boss queries until
        # the finder is about to close all outstanding attacks.
        def read(tx, user, slot):
            result = snapshot(tx, user, slot)
            if user == "2" and slot == "raid_run" and not resume_read.is_set():
                resume_read.set()
                self.assertTrue(settling.wait(10))
            return result

        def finish(tx, raid, owner, metric, killer, now):
            settling.set()
            return settle(tx, raid, owner, metric, killer, now)

        with patch.object(Activities, "snapshot", read), patch.object(raids, "_settle", finish):
            with ThreadPoolExecutor(max_workers=1) as pool:
                resume = pool.submit(self.post, "request_battle_return_check", "2", return_key=key)
                self.assertTrue(resume_read.wait(10))
                result = self.post("request_bigboss_result", "1", damage=self.boss["hp"])
                self.assertTrue(resume.result()["bigboss"])
        self.assertEqual(result["resultType"], 1)
        self.assertFalse(self.post("request_battle_return_check", "2", return_key=key)["bigboss"])
        self.assertEqual([row[2] for row in self.balances().values()], [60, 0])

    def test_concurrent_attacks_share_one_hp_budget_and_replay_each_receipt(self):
        users = ("1", "2")
        ready = Barrier(2, timeout=10)
        keys = {user: self.start(user)["seq"]["return_key"] for user in users}

        def finish(user):
            ready.wait()
            return self.post("request_bigboss_result", user, damage=350, medal_boost_rate=1)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = dict(zip(users, pool.map(finish, users)))
        self.assertCountEqual([result["damagePoint"] for result in results.values()], [0, 15])
        self.assertEqual(sum(row[2] for row in self.balances().values()), 60)
        self.assertCountEqual([result["resultType"] for result in results.values()], [1, 2])
        for user in users:
            retry = self.post("request_bigboss_result", user, damage=350, medal_boost_rate=1, session_id="retry")
            self.assertEqual(retry, results[user])
            self.assertFalse(self.post("request_battle_return_check", user, return_key=keys[user])["bigboss"])
        history = self.post("request_bigboss_history", **self.target, page_no=1)
        self.assertEqual(history["bossParam"]["hp"], 0)
        self.assertEqual([(hit["attackTotalValue"], hit["attackNum"]) for hit in history["historys"]],
                         [(350, 1), (150, 1)])

    def test_result_refreshes_the_whole_raid_badge(self):
        self.summon_raid("2")
        self.start("2")
        result = self.post("request_bigboss_result", "2", damage=100, medal_boost_rate=1)
        self.assertEqual(result["activeBoss"], 2)
        self.assertEqual(self.post("request_mypage", "2")["campaign"]["bigBoss"], 2)
        self.start("2")
        result = self.post("request_bigboss_result", "2", damage=400, medal_boost_rate=1)
        self.assertEqual(result["activeBoss"], 1)
        self.assertEqual(self.post("request_bigboss_list", "2", page_no=1)["bossNum"], 1)

    def test_finder_refresh_during_combat_does_not_move_the_assist_to_a_new_target(self):
        self.start("2")
        self.start("1")
        self.post("request_bigboss_result", damage=500, medal_boost_rate=1)
        self.summon_raid()
        fresh, = self.post("request_bigboss_list", page_no=1)["bossList"]
        self.assertNotEqual(fresh["uniqueID"], self.target["uid"])
        result = self.post("request_bigboss_result", "2", damage=500, medal_boost_rate=1)
        self.assertEqual(result["bossParam"]["uniqueID"], self.target["uid"])
        self.assertEqual((result["resultType"], result["bossParam"]["hp"]), (1, 0))
        self.assertEqual((result["ryo"], result["exp"], result["damagePoint"], result["findPoint"]),
                         (0, 0, 0, 0))
        self.assertEqual(self.post("request_bigboss_result", "2", damage=500, medal_boost_rate=1), result)
        live, = self.post("request_bigboss_list", page_no=1)["bossList"]
        self.assertEqual((live["uniqueID"], live["hp"]), (fresh["uniqueID"], fresh["hp"]))
        hit, = self.post("request_bigboss_history", "2", **self.target, page_no=1)["historys"]
        self.assertEqual((hit["user_id"], hit["attackTotalValue"]), (1, 500))

    def test_late_attack_keeps_its_defeat_result_across_two_new_bosses(self):
        self.start("2")
        self.start("1")
        self.post("request_bigboss_result", damage=500)
        self.summon_raid()
        other, = self.post("request_bigboss_list", page_no=1)["bossList"]
        self.post("request_bigboss_battleSeq", uid=other["uniqueID"], finder_id=other["finderID"],
                  lv=other["lv"], use_bp=1, helper_id=-1)
        self.post("request_bigboss_result", damage=other["hp"])
        self.summon_raid()
        current, = self.post("request_bigboss_list", page_no=1)["bossList"]
        before = self.balances()
        late = self.post("request_bigboss_result", "2", damage=350)
        self.assertEqual(late["bossParam"]["uniqueID"], self.target["uid"])
        self.assertEqual((late["resultType"], late["bossParam"]["hp"], late["damagePoint"]), (1, 0, 0))
        self.assertEqual(self.balances(), before)
        self.assertEqual(self.post("request_bigboss_list", page_no=1)["bossList"][0]["hp"], current["hp"])

    def test_expired_target_reports_escape_after_finder_refresh(self):
        self.start("2")
        with patch("game.server_clock.unix_seconds", return_value=self.boss["escapeTime"]):
            self.post("request_bigboss_top")
            result = self.post("request_bigboss_result", "2", damage=500, medal_boost_rate=1)
        self.assertEqual(result["bossParam"]["uniqueID"], self.target["uid"])
        self.assertTrue(result["bossParam"]["escaped"])
        self.assertEqual((result["resultType"], result["ryo"], result["exp"], result["damagePoint"]),
                         (3, 0, 0, 0))

    def test_escape_survives_finder_defeating_the_next_boss_before_assist_reports(self):
        self.post("request_bigboss_ready", "2", **self.target)
        self.start("2")
        self.post("request_useBp", "2")
        with patch("game.server_clock.unix_seconds", return_value=self.boss["escapeTime"]):
            self.summon_raid()
            other, = self.post("request_bigboss_list", page_no=1)["bossList"]
            target = dict(uid=other["uniqueID"], finder_id=other["finderID"], lv=other["lv"])
            self.post("request_bigboss_ready", **target)
            self.post("request_bigboss_battleSeq", **target, use_bp=1, helper_id=-1)
            self.post("request_useBp")
            self.post("request_bigboss_result", damage=other["hp"], medal_boost_rate=1)
            self.summon_raid()
            current, = self.post("request_bigboss_list", page_no=1)["bossList"]
            before = self.balances()
            attack = dict(damage=self.boss["hp"], medal_boost_rate=1)
            late = self.post("request_bigboss_result", "2", **attack)
            self.assertEqual(late["bossParam"]["uniqueID"], self.target["uid"])
            self.assertTrue(late["bossParam"]["escaped"])
            self.assertEqual((late["resultType"], late["ryo"], late["exp"],
                              late["damagePoint"], late["findPoint"]), (3, 0, 0, 0, 0))
            self.assertEqual(self.post("request_bigboss_result", "2", **attack), late)
            self.assertEqual(self.balances(), before)
            self.assertEqual(self.post("request_bigboss_list", page_no=1)["bossList"], [current])
