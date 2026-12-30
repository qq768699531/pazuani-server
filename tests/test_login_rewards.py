from game.automatic_rewards import CHARACTER_ATTACHMENT
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from unittest import mock

from tests import player_fixtures
from database import core
from database.activities import Activities
from database.mail import MailTransaction
from game import login_rewards
from game import wallet
from .test_simulated_routes import SignedRequestCase


class LoginRewardTests(SignedRequestCase):
    def setUp(self):
        super().setUp()
        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.clock = self.enterContext(mock.patch("game.server_clock.unix_seconds"))
        self.time(1)

    def time(self, day, month=2):
        self.clock.return_value = int(datetime(2028, month, day, tzinfo=timezone.utc).timestamp())

    def configure(self, kind="money", amount=None, month="2028-02"):
        rows = [dict(kind=kind, amount=i if amount is None else amount)
                for i in range(1, login_rewards.month_length(month)+1)]
        return login_rewards.save(self.db, month, rows, "")

    def login(self, mode=0, user="1", http=200):
        return self.post("request_loginbonus_itemget", user, rmode=mode, http=http)

    def test_login_without_reward_sheet_updates_solo_last_play_time_only(self):
        before = wallet.balance(self.db, "1")
        for _ in range(2):
            self.clock.return_value += 60
            data = self.login()
            self.assertEqual((data["usedSheetNo"], data["countLogin"], data["countLoginTotal"]), (-1, 0, 0))
            self.assertIsNone(data["getItemLogin"])
            self.assertIsNone(data["getItemTotalLogin"])
            solo, = self.post("request_battle_friend_list", big_boss=False)["drawList"]
            self.assertEqual(solo["param"]["friend_id"], -1)
            self.assertEqual(solo["param"]["last_login"], self.clock.return_value)
        with core.transaction(self.db, Activities) as tx:
            for key in ("login.day", "login.month.2028-02", "login.total"):
                self.assertEqual(tx.value("1", key, -1), -1)
        self.assertEqual(wallet.balance(self.db, "1"), before)

    def test_unconfigured_pending_and_preview_do_not_consume_entitlement(self):
        first_login = self.clock.return_value
        self.assertEqual(self.login()["usedSheetNo"], -1)
        self.clock.return_value += 60
        self.login(1, http=503)
        self.login(user="absent", http=409)
        self.configure()
        self.assertEqual(self.login(user="2")["usedSheetNo"], -1)
        with core.transaction(self.db, Activities) as tx:
            self.assertEqual(tx.value("2", "login.last", -1), -1)
        player_fixtures.mark_tutorial_complete(self.db, "2")
        self.assertEqual(self.login(user="2")["countLoginTotal"], 1)
        preview = self.login(1)
        self.assertEqual((preview["countLogin"], preview["nextDaySec"]), (0, 86400 - 60))
        self.assertEqual(preview["iconNum"], [1, 2, 3, 4, 5, 6])
        self.assertIsNone(preview["getItemLogin"])
        with core.transaction(self.db, Activities) as tx:
            self.assertEqual(tx.value("1", "login.last"), first_login)
        self.assertEqual(self.login()["getItemLogin"]["itemType"], 4)
        self.time(22)
        self.assertEqual(self.login()["getItemLogin"]["itemGetNum"], 2)

    def test_leap_month_end_rollover_and_all_page_boundaries(self):
        self.configure()
        self.configure("anitama", 3, "2028-03")
        before = wallet.balance(self.db, "1")
        for day in range(1, 30):
            self.time(day)
            data = self.login()
            self.assertEqual(data["countLoginTotal"], day)
            self.assertEqual(len(data["iconList"]), 6)
            self.assertEqual(data["iconNum"][data["countLogin"]-1], day)
            self.assertEqual(data["getItemLogin"]["itemGetNum"], day)
        self.assertEqual(data["iconNum"], [24, 25, 26, 27, 28, 29])
        self.assertEqual(self.login(1)["countLogin"], 6)
        self.time(1, 3)
        data = self.login()
        self.assertEqual((data["countLogin"], data["countLoginTotal"]), (1, 30))
        self.assertEqual(data["getItemLogin"]["itemType"], 6)
        self.assertEqual(data["iconList"], [183]*6)
        self.assertEqual(wallet.balance(self.db, "1"),
                         dict(money=before["money"]+435, anitama=before["anitama"]+3))

    def test_friend_limit_and_retries(self):
        self.configure("friend", 20)
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "friend", 99993)
        reward = self.login()["getItemLogin"]
        self.assertEqual((reward["itemType"], reward["itemGetNum"], reward["commonVar00"]), (5, 6, 99999))
        self.time(2)
        self.assertIsNone(self.login()["getItemLogin"])
        self.assertEqual(self.login(1)["countLoginTotal"], 2)
        self.assertEqual(self.login()["usedSheetNo"], -1)

    def test_overflow_goes_to_one_mail_and_failure_rolls_back(self):
        before = wallet.balance(self.db, "1")
        for month, kind in ((2, "money"), (3, "anitama")):
            self.time(1, month)
            self.configure(kind, wallet.MAX_INT, f"2028-{month:02d}")
            with mock.patch.object(MailTransaction, "add_mail_reward", side_effect=OverflowError):
                self.login(http=409)
            self.assertEqual(self.post("request_mail_num")["notOpenNum"], month-2)
            result = self.login()
            self.assertIsNone(result["getItemLogin"])
            self.assertEqual(result["countLoginTotal"], month-1)
            self.assertEqual(self.login()["usedSheetNo"], -1)
            self.assertEqual(wallet.balance(self.db, "1"), before)
            messages = self.post("request_mail_list", page=1)["mailList"]
            self.assertEqual(len(messages), month-1)
            with core.transaction(self.db, MailTransaction, write=False) as tx:
                row, = tx.unclaimed_rewards("1", messages[0]["uid"], CHARACTER_ATTACHMENT)
                self.assertEqual(row[1:3], (wallet.MAX_INT, 0) if month == 2 else (0, wallet.MAX_INT))
                self.assertEqual(row[3:], (None, 0, None))
            preview = self.post("request_mail_open", uid=messages[0]["uid"])
            self.assertIn("未受領", preview["mail"]["body"])
            self.assertEqual((preview["money"], preview["anitama"]), (0, 0))
            self.assertEqual(self.post("request_mail_num")["notOpenNum"], month-1)
            self.assertEqual(self.post("request_update_money"), before)

    def test_concurrent_claim_and_edit_do_not_duplicate_a_day(self):
        saved = self.configure("money", 25)
        before = wallet.balance(self.db, "1")["money"]
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: self.login(), range(4)))
        self.assertEqual(sum(r["getItemLogin"] is not None for r in results), 1)
        rows = [dict(kind="money", amount=12)]*29
        login_rewards.save(self.db, "2028-02", rows, saved["revision"])
        self.assertEqual(self.login()["usedSheetNo"], -1)
        self.assertEqual(wallet.balance(self.db, "1")["money"], before+25)
        self.time(2)
        self.assertEqual(self.login()["getItemLogin"]["itemGetNum"], 12)
