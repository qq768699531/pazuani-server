"""Sugoroku lap milestones, key inventory and mail claims on disposable MySQL."""

from game.player import consume_item
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from tests import player_fixtures
from database import core
from database.activities import Activities
from game import player_edits as admin_player
from game import server_clock
from tests import fixtures, test_board_events


class BoardKeys(test_board_events.BoardEventCase):
    roll = test_board_events.BoardEvents.roll
    land = test_board_events.BoardEvents.land

    def milestone(self, lap):
        with core.transaction(self.db, Activities) as tx:
            tx.put("7", "sugoroku.laps", lap-1)
            tx.put("7", "sugoroku.pos", 49)
        board = self.roll(1)
        result = self.land(board, 1, 1)
        self.assertEqual(self.land(board, 1, 1), result)
        self.assertEqual(result["lap_num"], lap)
        self.assertTrue(result["is_goal_reward"])
        return result["goal_reward_name"]

    def items(self):
        return {row["item_id"]: row["num"] for row in self.act("user_item")["user_items"]}

    def test_key_definitions_do_not_start_with_free_keys(self):
        for key, name, icon in ((25, "銅", 180), (26, "銀", 181), (27, "金", 182)):
            param = self.act("item_param", itm_id=key)["item_param"]
            self.assertEqual((param["name"], param["icon_id"], param["use_item_id"]),
                             (name+"ダルマの鍵", icon, key))
        self.assertEqual(self.items(), {})

    @patch("game.event_boards.draw_reward", lambda _: 40)
    def test_forty_laps_from_a_fresh_save_unlock_flower_road(self):
        now = server_clock.unix_seconds()
        with patch("game.server_clock.unix_seconds") as clock:
            # Fix die faces and allow natural BP recovery. No direct inventory or lap setup.
            for turn in range(120):
                clock.return_value = now + (turn + 1)*3600
                faces, target = (([6, 5, 5], 17), ([6, 5, 5], 33), ([6, 6, 5], 1))[turn % 3]
                land = self.land(self.roll(faces), target, int(target == 1))
                self.assertEqual(land["lap_num"], (turn + 1)//3)
            self.assertEqual(self.act("mail_num")["notOpenNum"], 40)
            stages = self.act("mypage_stage", cam_mode=True, adv_event_mode=False)["stage_array"]
            stage, = (s for s in stages if s["stage_name"] == "加護の花道")
            self.assertEqual(self.act("unlock_keybattle", val00=stage["stage_id"])["iResultNo"], 1)
            self.act("mail_all_open")
            self.assertEqual(self.items(), {25: 1, 26: 2, 27: 1})
            self.assertEqual(self.act("unlock_keybattle", val00=stage["stage_id"])["iResultNo"], 0)
            self.assertEqual(self.items().get(27, 0), 0)
            area, = self.act("mypage_area", stage_id=stage["stage_id"], cam_mode=True)["area_array"]
            self.assertEqual(area["area_id"], 65101)

    def test_lap_reward_mail_displays_the_prize_on_a_separate_line(self):
        # Android 6.3.0 MyPageMail.Mail.Start assigns data.body directly to the label.
        self.milestone(1)
        row, = self.act("mail_list", page=1)["mailList"]
        opened = self.act("mail_open", uid=row["uid"])
        self.assertEqual(opened["mail"]["body"], "1周目達成の報酬\n100両")
        self.assertEqual(opened["money"], 100)

    def test_gold_key_is_delivered_at_laps_40_and_55_and_claims_only_once(self):
        self.assertIn("金ダルマの鍵", self.milestone(40))
        self.assertEqual(self.items(), {})
        mail, = self.act("mail_list", page=1)["mailList"]
        hidden = self.act("mail_open", "8", uid=mail["uid"])
        self.assertIn("メール一覧", hidden["mail"]["body"])
        self.assertFalse(hidden["updateItem"])
        first = self.act("mail_open", uid=mail["uid"])
        self.assertEqual((first["money"], first["updateItem"]), (0, True))
        self.assertFalse(self.act("mail_open", uid=mail["uid"])["updateItem"])
        self.assertEqual(self.items(), {27: 1})
        self.assertIn("金ダルマの鍵", self.milestone(55))
        self.act("mail_all_open")
        self.act("mail_all_open")
        self.assertEqual(self.items(), {27: 2})

    def test_lap_mail_is_atomic_when_key_inventory_is_full(self):
        self.milestone(1)
        self.milestone(40)
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "7", 27, "fixture", 2**31-1, 182)
        before = self.money()
        self.assertEqual(self.act("mail_all_open")["money"], 100)
        self.assertEqual(self.money(), before + 100)
        self.assertEqual(self.act("mail_num")["notOpenNum"], 1)
        with core.transaction(self.db, Activities) as tx:
            consume_item(tx, "7", 27, 1)
        self.assertEqual(self.act("mail_all_open")["money"], 0)
        self.assertEqual(self.items(), {27: 2**31-1})

    def test_full_wallet_does_not_block_separate_key_letter(self):
        self.milestone(1)
        self.milestone(40)
        fixtures.update_wallet(self.db, "7", 2**31-1, 0)
        self.assertEqual(self.act("mail_all_open")["money"], 0)
        self.assertEqual(self.items(), {27: 1})
        self.assertEqual(self.act("mail_num")["notOpenNum"], 1)

    def test_item_attachment_visible_but_read_only_in_player_detail(self):
        self.milestone(40)
        row, = admin_player.player_detail(self.db, "7")["mail"]
        self.assertEqual((row["item_id"], row["item_num"], row["claimed"]), (27, 1, False))
        for change in (dict(item_id=3), dict(item_num=99), dict(claimed=True)):
            with self.assertRaises(ValueError):
                admin_player.update_mail(self.db, "7", row["uid"], change, row["revision"])
        edited = admin_player.update_mail(self.db, "7", row["uid"], dict(subject="Updated"), row["revision"])
        self.assertEqual((edited["subject"], edited["item_id"], edited["item_num"]), ("Updated", 27, 1))
        self.act("mail_open", uid=row["uid"])
        after, = admin_player.player_detail(self.db, "7")["mail"]
        self.assertEqual((after["item_id"], after["item_num"], after["claimed"]), (27, 1, True))

    def test_admin_cannot_hide_an_unclaimed_key_by_marking_mail_read(self):
        self.milestone(40)
        row, = admin_player.player_detail(self.db, "7")["mail"]
        with self.assertRaisesRegex(ValueError, "unclaimed"):
            admin_player.update_mail(self.db, "7", row["uid"], dict(opened=True), row["revision"])
        self.assertEqual(self.act("mail_num")["notOpenNum"], 1)
        self.act("mail_all_open")
        self.assertEqual(self.items(), {27: 1})
        claimed, = admin_player.player_detail(self.db, "7")["mail"]
        unread = admin_player.update_mail(self.db, "7", row["uid"], dict(opened=False), claimed["revision"])
        admin_player.update_mail(self.db, "7", row["uid"], dict(opened=True), unread["revision"])
        self.assertFalse(self.act("mail_open", uid=row["uid"])["updateItem"])
        self.assertEqual(self.items(), {27: 1})

    def test_single_and_batch_claim_race_cannot_duplicate_copper_or_silver_keys(self):
        for lap, color in ((2, "銅"), (5, "銀"), (20, "銀")):
            self.assertIn(color+"ダルマの鍵", self.milestone(lap))
        uid = self.act("mail_list", page=1)["mailList"][0]["uid"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            single = pool.submit(self.act, "mail_open", uid=uid)
            batch = pool.submit(self.act, "mail_all_open")
            single.result()
            batch.result()
        self.assertEqual(self.items(), {25: 1, 26: 2})
        self.assertEqual(self.act("mail_num")["notOpenNum"], 0)
