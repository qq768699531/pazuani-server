"""Published v63000 mail requests."""

from game.automatic_rewards import deliver_mail
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests import mail_fixtures, player_fixtures
from database import core
from database.activities import Activities
from database.mail import MailTransaction
import database.core
from database.tables import ItemMaster
from game import wallet
from tests import fixtures
from tests.test_simulated_routes import SignedRequestCase


class PlayerOperationTests(SignedRequestCase):
    def test_operator_actions_reach_only_the_selected_player(self):
        from game import player_operations as operations, mobage_account

        player_fixtures.mark_tutorial_complete(self.db, "1")
        with core.transaction(self.db, Activities) as tx:
            mobage_account.initialize_name(tx, "1", tx.home_settings("1")[0])
        book = self.post("request_dukan")
        self.assertEqual(book["chara_array"][0]["param"]["em_id"], 41)

        def command(action, **fields):
            return dict(user_id="1", action=action, expected=operations.target(self.db, "1")["revision"], **fields)

        letter = command("mail", subject="维护通知", body="感谢支持\n请重新登录")
        operations.apply(self.db, letter)
        with self.assertRaises(operations.Conflict):
            operations.apply(self.db, letter)
        row, = self.post("request_mail_list", page=1)["mailList"]
        self.assertFalse(row["read"])
        opened = self.post("request_mail_open", uid=row["uid"])
        self.assertEqual(opened["mail"], dict(subject="维护通知", body="感谢支持\n请重新登录", isHTML=False))
        self.assertEqual((opened["money"], opened["anitama"], opened["updateItem"]), (0, 0, False))
        gift = command("gift", item_id=25, amount=3)
        ready = Barrier(2, timeout=10)

        def submit(_):
            ready.wait()
            try:
                operations.apply(self.db, gift)
            except operations.Conflict:
                return False
            return True

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(submit, range(2)), [True, False])
        self.assertEqual([(r["item_id"], r["num"]) for r in self.post("request_user_item")["user_items"]], [(25, 3)])
        self.assertEqual(len(self.post("request_mail_list", page=1)["mailList"]), 1)
        self.assertEqual(self.post("request_mail_list", "2", page=1)["mailList"], [])
        self.assertEqual(self.post("request_user_item", "2")["user_items"], [])
        operations.apply(self.db, command("rename", name="青松"))
        self.assertEqual(self.post("request_my_friend_data")["userName"], "青松")
        with core.read(self.db, Activities) as tx:
            self.assertEqual(tx.account_display_name("1"), "青松")
        self.assertEqual(self.post("request_dukan"), book)

    def test_operator_failure_after_delivery_rolls_back_and_keeps_confirmation_valid(self):
        from unittest.mock import patch
        from game import player_operations as operations

        command = dict(action="mail", user_id="1", expected=operations.target(self.db, "1")["revision"],
                       subject="公告", body="正文")
        with patch.object(operations.counters, "put", side_effect=OverflowError), self.assertRaises(OverflowError):
            operations.apply(self.db, command)
        self.assertEqual(self.post("request_mail_list", page=1)["mailList"], [])
        operations.apply(self.db, command)
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 1)


class MailLiveTests(SignedRequestCase):
    def test_two_players_can_collect_first_key_by_single_and_batch_open(self):
        users = ("1", "2")
        with core.transaction(self.db, MailTransaction) as tx:
            for user in users:
                deliver_mail(tx, user, "key", "鍵", "銅", "2026-12-04", 0, 0, 0, item_id=25, item_num=1)
        ready = Barrier(2, timeout=10)

        def collect(user):
            ready.wait()
            if user == "1":
                return self.post("request_mail_open", user, uid="key")
            return self.post("request_mail_all_open", user)

        with ThreadPoolExecutor(2) as pool:
            single, batch = pool.map(collect, users)
        self.assertTrue(single["updateItem"])
        self.assertEqual(batch["money"], 9)
        for user in users:
            self.assertFalse(self.post("request_mail_open", user, uid="key")["updateItem"])
            items = self.post("request_user_item", user)["user_items"]
            self.assertEqual([(r["item_id"], r["num"]) for r in items], [(25, 1)])

    def test_client_cannot_supply_an_amount_or_select_a_subset_for_batch(self):
        self.post("request_mail_open", uid="one", money=999, http=400)
        self.post("request_mail_all_open", uid="one", http=400)
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 1)
        self.assertEqual(self.post("request_update_money"), {"money": 17, "anitama": 4})

    def test_batch_keeps_only_unaffordable_letters_unread(self):
        fixtures.update_wallet(self.db, "1", wallet.MAX_INT - 5, 4)
        mail_fixtures.deliver(self.db, "1", "last", "題", "本文", "2026-12-03", False, money=1)
        self.assertEqual(self.post("request_mail_all_open")["money"], 5)
        self.assertEqual(self.post("request_update_money"), {"money": wallet.MAX_INT, "anitama": 6})
        self.assertEqual(self.post("request_mail_open", uid="one")["money"], 0)
        preview = self.post("request_mail_open", uid="last")
        self.assertIn("未受領", preview["mail"]["body"])
        self.assertEqual(preview["money"], 0)
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 1)
        fixtures.update_wallet(self.db, "1", wallet.MAX_INT - 1, 6)
        self.assertEqual(self.post("request_mail_all_open")["money"], 1)
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 0)

    def test_one_remaining_key_slot_goes_to_first_fitting_letter_without_splitting(self):
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", 27, "fixture", wallet.MAX_INT - 1, 182)
        with core.transaction(self.db, MailTransaction) as tx:
            for uid, coins, amount in (("a", 10, 2), ("b", 20, 1), ("c", 30, 1)):
                deliver_mail(tx, "1", uid, "鍵", "本文", "2026-12-04", 0, coins, 0,
                                item_id=27, item_num=amount)
        result = self.post("request_mail_all_open")
        self.assertEqual((result["money"], result["anitama"]), (25, 2))
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 2)
        for uid in ("a", "c"):
            letter = self.post("request_mail_open", uid=uid)
            self.assertIn("未受領", letter["mail"]["body"])
            self.assertEqual((letter["money"], letter["updateItem"]), (0, False))
        self.assertEqual(self.post("request_mail_all_open")["money"], 0)
        self.assertEqual(self.post("request_user_item")["user_items"][0]["num"], wallet.MAX_INT)

    def test_unavailable_attachments_defer_whole_letters_without_blocking_other_mail(self):
        with core.transaction(self.db, MailTransaction) as tx:
            deliver_mail(tx, "1", "key", "鍵", "本文", "2026-12-04", 0, 10, 0, item_id=27, item_num=1)
            deliver_mail(tx, "1", "unit", "武将", "本文", "2026-12-05", 0, 20, 0)
            conn = tx.connection
            key = conn.get(ItemMaster, item_id=27)
            conn.remove(ItemMaster, item_id=27)
            Activities(conn).put("1", "mail.character.unit", 73)
        unit = self.catalog.pop(73)
        for uid in ("key", "unit"):
            preview = self.post("request_mail_open", uid=uid)
            self.assertIn("未受領", preview["mail"]["body"])
            self.assertIn("本文", preview["mail"]["body"])
            self.assertFalse(preview["updateItem"] or preview["updateChara"])
            self.assertEqual(preview["money"], 0)
        self.assertEqual(self.post("request_mail_all_open")["money"], 5)
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 2)
        self.assertEqual(self.post("request_user_item")["user_items"], [])
        self.catalog[73] = unit
        with database.core.transaction(self.db) as conn:
            conn.add(key)
        self.assertEqual(self.post("request_mail_all_open")["money"], 30)
        self.assertEqual(self.post("request_mail_all_open")["money"], 0)
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 0)
        item, = self.post("request_user_item")["user_items"]
        self.assertEqual((item["item_id"], item["num"]), (27, 1))
        self.assertCountEqual([c["char_id"] for c in self.post("request_stock")["stock_array"]], [41, 73])

    def test_mismatched_inventory_type_keeps_attachment_unclaimed(self):
        player_fixtures.put_item(self.db, "1", 27, 2, 26, "鍵", "鍵", 27, 182)
        with core.transaction(self.db, MailTransaction) as tx:
            deliver_mail(tx, "1", "key", "鍵", "本文", "2026-12-04", 0, 10, 0, item_id=27, item_num=1)
        preview = self.post("request_mail_open", uid="key")
        self.assertIn("未受領", preview["mail"]["body"])
        self.assertEqual((preview["money"], preview["updateItem"]), (0, False))
        self.assertEqual(self.post("request_mail_all_open")["money"], 5)
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 1)
        self.assertEqual(self.post("request_user_item")["user_items"][0]["num"], 2)

    def test_batch_claim_cannot_credit_a_reward_without_a_matching_message(self):
        with database.core.connect(self.db) as db:
            db.execute("INSERT INTO mail_rewards (user_id,uid,money,anitama,claimed) "
                       "VALUES ('1','other',99,88,0)")
            db.commit()
        result = self.post("request_mail_all_open")
        self.assertEqual((result["money"], result["anitama"]), (5, 2))
        self.assertEqual(self.post("request_update_money"), {"money": 22, "anitama": 6})
        self.assertEqual(self.post("request_mail_num", "2")["notOpenNum"], 1)

    def test_all_mail_and_single_open_share_receipts_across_pages(self):
        for index in range(20):
            mail_fixtures.deliver(self.db, "1", str(index), "題", "本文", "2026-12-03", False, money=1)
        self.assertEqual(self.post("request_mail_list", page=2)["mailList"][0]["uid"], "one")
        self.assertEqual(self.post("request_mail_open", uid="0")["money"], 1)
        with ThreadPoolExecutor(max_workers=2) as executor:
            single = executor.submit(self.post, "request_mail_open", uid="one")
            batch = executor.submit(self.post, "request_mail_all_open")
            first, second = single.result(), batch.result()
        self.assertEqual(first["money"] + second["money"], 24)
        self.assertEqual(first["anitama"] + second["anitama"], 2)
        self.assertEqual(self.post("request_mail_all_open"), dict(
            money=0, anitama=0, gachaPossible=False, getAdvPartStageNameList=[], getAdvPartCharaNameList=[]))
        self.assertEqual(self.post("request_mail_open", uid="one")["money"], 0)
        self.assertEqual(self.post("request_update_money"), {"money": 42, "anitama": 6})
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 0)
        self.assertEqual(self.post("request_mail_num", "2")["notOpenNum"], 1)

    def setUp(self):
        super().setUp()
        fixtures.update_wallet(self.db, "1", 17, 4)
        mail_fixtures.deliver(self.db, "1", "one", "題", "<b>本文</b>", "2026-12-01", True,
                     money=5, anitama=2)
        mail_fixtures.deliver(self.db, "2", "other", "題", "本文", "2026-12-02", False, money=9)

    def test_single_open_returns_only_the_credited_delta_and_replays_only_the_body(self):
        row, = self.post("request_mail_list", page=1)["mailList"]
        self.assertFalse(row["read"])
        self.assertEqual(self.post("request_update_money"), {"money": 17, "anitama": 4})
        foreign = self.post("request_mail_open", uid="other")
        missing = self.post("request_mail_open", uid="expired")
        self.assertEqual(foreign, missing)
        self.assertIn("メール一覧", missing["mail"]["body"])
        self.assertFalse(missing["mail"]["isHTML"])
        self.assertEqual((missing["money"], missing["anitama"]), (0, 0))
        self.assertFalse(missing["updateChara"] or missing["updateItem"])
        self.assertEqual(self.post("request_mail_num", "2")["notOpenNum"], 1)
        self.post("request_mail_open", uid=1, http=400)
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 1)
        result = self.post("request_mail_open", uid=row["uid"])
        self.assertEqual(result["mail"], {"subject": "題", "body": "<b>本文</b>", "isHTML": True})
        self.assertEqual((result["money"], result["anitama"]), (5, 2))
        self.assertFalse(any(result[key] for key in ("updateChara", "updateItem", "updateEvo",
                                                    "gachaPossible", "getAdvPartStageNameList",
                                                    "getAdvPartCharaNameList")))
        session = self.post("request_token_credential", verifier="")["session_id"]
        replay = self.post("request_mail_open", uid="one", session_id=session)
        self.assertEqual(replay, dict(result, money=0, anitama=0))
        self.assertEqual(self.post("request_update_money", session_id=session), {"money": 22, "anitama": 6})
        self.assertEqual(self.post("request_mypage", session_id=session)["new_mail_num"], 0)
        self.assertTrue(self.post("request_mail_list", page=1)["mailList"][0]["read"])
        self.assertEqual(self.post("request_mail_num", "2")["notOpenNum"], 1)
