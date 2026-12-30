"""PazuB 6.3.0 MyPageCharaAwake -> MyPageArmyGiftTask, signed route regression."""
import json
from unittest.mock import patch

from tests import mail_fixtures
from admin import definitions as admin_definitions, player as admin_player
from game import server_clock
from tests.test_board_events import BoardEventCase


class AwakeningRoute(BoardEventCase):
    def win(self, route, area, char):
        self.start(route)
        self.act("use_bp_awake_event")
        result = self.clear(area)
        drop, = result["chara_array"]
        self.assertEqual(drop["char_id"], char)
        return dict(char_id=char, serial_no=drop["serial_no"])

    def synth(self, base, material):
        self.act("grace_synth", synth_json=json.dumps(dict(base, material=[material])))

    def special_pair(self):
        self.synth(*(self.win("awake_event_special", 62002, 25) for _ in range(2)))

    def test_grace_synth_gives_the_announced_next_unit_once(self):
        now = server_clock.unix_seconds()
        with patch("game.server_clock.unix_seconds", return_value=now) as clock:
            self.synth(*(self.win("awake_event", 62001, 21) for _ in range(2)))
            self.act("awake_event_reward")
            self.assertEqual(self.act("mypage")["insessionAwakeEvent"], 2)
            clock.return_value += 10803
            self.special_pair()
            before = self.money()
            result = self.act("awake_event_special_reward")
            self.assertTrue(result["next"])
            self.assertEqual(result["nextChara"]["em_id"], 29)
            # MyPageArmyGiftTask prints both values directly after ★.
            self.assertEqual((result["nowChara"]["rarity"], result["nextChara"]["rarity"]),
                             (self.catalog[25]["star_level"], self.catalog[29]["star_level"]))
            self.assertEqual(self.money(), before + 100)
            self.act("adv_part_chara_get", chara_id_list="[29]")
            self.assertEqual(len(self.act("stock")["stock_array"]), 4)
            self.assertFalse(self.act("awake_event_special_reward")["next"])
            self.assertEqual(self.money(), before + 100)
            self.assertEqual(self.act("mail_num")["notOpenNum"], 0)
            drop = self.win("awake_event_special", 62002, 29)
            self.assertEqual(drop["serial_no"], 1)
            self.synth(dict(char_id=29, serial_no=0), drop)
            before = self.money()
            self.assertFalse(self.act("awake_event_special_reward")["next"])
            self.assertEqual(self.money(), before + 100)
            self.assertEqual(len(self.act("stock")["stock_array"]), 4)
            view = self.act("awake_event_special")
            self.assertEqual((view["totalAwakeLv"], view["nextPoint"]), (1, 1))

    def test_overflow_keeps_mail_unread_until_room_then_claims_once(self):
        self.special_pair()
        with patch("game.shop_limits.INITIAL_STORAGE", 2):
            self.assertTrue(self.act("awake_event_special_reward")["next"])
            self.assertFalse(self.act("awake_event_special_reward")["next"])
            row, = self.act("mail_list", page=1)["mailList"]
            entry, = admin_definitions.player_detail(self.db, "7")["mail"]
            with self.assertRaisesRegex(ValueError, "unclaimed"):
                admin_player.update_mail(self.db, "7", row["uid"], dict(opened=True), entry["revision"])
            before = self.money()
            for _ in range(2):
                preview = self.act("mail_open", uid=row["uid"])
                self.assertIn("未受領", preview["mail"]["body"])
                self.assertIn(self.catalog[29]["param"]["em_name"], preview["mail"]["body"])
                self.assertFalse(preview["updateChara"])
                self.assertEqual(preview["money"], 0)
            mail_fixtures.deliver(self.db, "7", "ordinary", "通常", "", "2026-01-01", False, money=7)
            self.assertEqual(self.act("mail_all_open")["money"], 7)
            self.assertEqual(self.act("mail_all_open")["money"], 0)
            self.assertEqual(self.money(), before + 7)
            self.assertEqual(len(self.act("stock")["stock_array"]), 2)
            unread = [m for m in self.act("mail_list", page=1)["mailList"] if not m["read"]]
            self.assertEqual(unread, [row])
            self.assertEqual(self.act("mail_num")["notOpenNum"], 1)
        mail = self.act("mail_open", uid=row["uid"])
        self.assertIn("空き1枠", mail["mail"]["subject"])
        self.assertEqual(mail["mail"]["body"], f'覚醒報酬\n{self.catalog[29]["param"]["em_name"]} Lv1 ×1')
        self.assertTrue(mail["updateChara"])
        self.assertFalse(mail["updateItem"])
        self.assertFalse(self.act("mail_open", uid=row["uid"])["updateChara"])
        self.act("mail_all_open")
        self.assertEqual(len(self.act("stock")["stock_array"]), 3)

    def test_all_open_also_grants_overflow_once(self):
        self.special_pair()
        with patch("game.shop_limits.INITIAL_STORAGE", 2):
            self.act("awake_event_special_reward")
        self.act("mail_all_open")
        self.act("mail_all_open")
        self.assertEqual(len(self.act("stock")["stock_array"]), 3)
