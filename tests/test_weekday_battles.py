"""Official event calendar and paid battle boundaries, using the signed routes."""
import json
from datetime import datetime, timezone
from unittest.mock import patch

from game import wallet
from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase


MONDAY = int(datetime(2030, 1, 7, tzinfo=timezone.utc).timestamp())


class WeekdayTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    def event(self):
        result = self.post("request_mypage_stage", cam_mode=True, adv_event_mode=False)
        event, = (s for s in result["stage_array"] if s["stage_id"] in range(640, 647))
        areas = self.post("request_mypage_area", stage_id=event["stage_id"], cam_mode=True)["area_array"]
        self.assertEqual(len(areas), 3)
        return event, areas

    @patch("game.server_clock.unix_seconds")
    def test_all_seven_days_have_three_difficulties_and_matching_elements(self, clock):
        clock.return_value = MONDAY
        for day, (name, element) in enumerate(zip("魔炎氷嵐聖", (4, 0, 1, 2, 3))):
            clock.return_value = MONDAY + day * 86400
            event, areas = self.event()
            self.assertIn(name, event["stage_name"])
            self.assertEqual(event["cam_end_date"], clock.return_value + 86400)
            for i, area in enumerate(areas):
                args = dict(area_id=area["area_id"], cam_mode=True)
                preview = self.post("request_mypage_battle_start", **args)["area_param"]
                self.assertEqual(preview["area_consumption"], area["area_consumption"])
                self.post("request_adv_part_data", adv_part_id=0, area_id=area["area_id"])
                with patch("game.battle_drops.secrets.randbelow", return_value=0):
                    seq = self.post("request_battleSeq", **args, help_user_id=-1)
                waves = seq["battle_sequence"]
                self.assertEqual({w["slot_array"][0]["param"]["em_attribute"] for w in waves}, {element})
                icons = [d["type"] for w in waves for d in w["drop_array"]]
                self.assertTrue(icons)
                self.assertEqual([n for n, icon in enumerate(icons) if icon in range(12, 45, 8)],
                                 [len(waves) - 1] if i == 2 else [])
        for day in (5, 6):
            clock.return_value = MONDAY + day * 86400
            event, areas = self.event()
            self.assertEqual(event["stage_name"], "一攫千金")
            args = dict(area_id=areas[0]["area_id"], cam_mode=True)
            before = wallet.balance(self.db, "1")["money"]
            self.post("request_battleSeq", **args, help_user_id=-1)
            self.post("request_useStamina", **args, use_stamina=-1)
            result = self.post("request_battle_clr", btlclr_json=json.dumps(args))
            self.assertGreater(result["get_money"], 100)
            self.assertEqual(result["evo_item_array"], [])
            self.assertEqual(wallet.balance(self.db, "1")["money"], before + result["get_money"])

    @patch("game.server_clock.unix_seconds", return_value=MONDAY + 86400)
    def test_expiry_blocks_unpaid_sequence_but_allows_single_paid_clear(self, clock):
        event, areas = self.event()
        args = dict(area_id=areas[-1]["area_id"], cam_mode=True)
        self.post("request_battleSeq", **dict(args, cam_mode=False), help_user_id=-1, expected=400)
        with patch("game.battle_drops.secrets.randbelow", return_value=0):
            seq = self.post("request_battleSeq", **args, help_user_id=-1)
        def resume():
            return self.post("request_battle_return_check", return_key=seq["return_key"])["battle"]
        self.assertTrue(resume())
        clock.return_value += 86400
        self.assertFalse(resume())
        self.post("request_mypage_area", stage_id=event["stage_id"], cam_mode=True, expected=400)
        self.post("request_useStamina", **args, use_stamina=-1, expected=400)
        clock.return_value -= 1
        self.post("request_useStamina", **args, use_stamina=-1)
        clock.return_value += 1
        self.assertTrue(resume())
        result = self.post("request_battle_clr", btlclr_json=json.dumps(args))
        self.assertIn("炎の神酒", [row["evolveitem_name"] for row in result["evo_item_array"]])
        self.post("request_battle_clr", btlclr_json=json.dumps(args), expected=400)
        self.post("request_battleSeq", **args, help_user_id=-1, expected=400)

    @patch("game.server_clock.unix_seconds", return_value=MONDAY + 5 * 86400)
    def test_three_event_clears_open_the_end_of_cycle_synthesis_bonus(self, clock):
        _, areas = self.event()
        args = dict(area_id=areas[0]["area_id"], cam_mode=True)
        for _ in range(3):
            self.assertFalse(self.post("request_syn_cam")["enableFlag"])
            self.post("request_battleSeq", **args, help_user_id=-1)
            self.post("request_useStamina", **args, use_stamina=-1)
            self.post("request_battle_clr", btlclr_json=json.dumps(args))
        self.assertFalse(self.post("request_syn_cam")["enableFlag"])
        clock.return_value = MONDAY + 8 * 86400
        active = self.post("request_syn_cam")
        self.assertEqual(active, dict(enableFlag=True, rate=0.5, last_second=172800))
        page = self.post("request_mypage_chara")
        self.assertEqual(page["synCamData"], active)
        # MyPageCharaWork.RequestStockChara refreshes only stock and count.
        refresh = self.post("request_mypage_chara_stockchara")
        self.assertEqual(refresh, {"stockCharaList": page["stockCharaList"]})
        self.assertEqual(self.post("request_num_stock_chara")["num"], len(refresh["stockCharaList"]))
        # The sale halves the bill. Big success multiplies the new exp only.
        # LV2 的原价为 100 × 1.25，半价 62.5 按原包向上取整。
        for roll, bonus, xp, fee in ((99, 0, 150, 50), (0, 1, 375, 63)):
            self.post("request_battleSeq", area_id=2001, cam_mode=False, help_user_id=-1)
            self.post("request_useStamina", area_id=2001, cam_mode=False, use_stamina=-1)
            unit, = self.post("request_battle_clr", btlclr_json='{"area_id":2001}')["chara_array"]
            body = dict(char_id=1, serial_no=0,
                        material=[dict(char_id=unit["char_id"], serial_no=unit["serial_no"])])
            before = wallet.balance(self.db, "1")["money"]
            with patch("game.character_synthesis.randbelow", return_value=roll):
                result = self.post("request_synth", synth_json=json.dumps(body))
            self.assertEqual((result["bonus_id"], result["new_param"]["exp"]), (bonus, xp))
            self.assertEqual(result["new_ryo"], before - fee)
            self.assertEqual(wallet.balance(self.db, "1")["money"], before - fee)
        clock.return_value += 172800
        self.assertFalse(self.post("request_syn_cam")["enableFlag"])

    @patch("game.server_clock.unix_seconds", return_value=MONDAY)
    def test_two_extra_starter_lines_can_be_acquired_on_their_own_days(self, clock):
        for day, unit in ((0, 17), (4, 13)):
            clock.return_value = MONDAY + day * 86400
            _, areas = self.event()
            args = dict(area_id=areas[0]["area_id"], cam_mode=True)
            with patch("game.battle_drops.secrets.randbelow", return_value=0):
                self.post("request_battleSeq", **args, help_user_id=-1)
            self.post("request_useStamina", **args, use_stamina=-1)
            result = self.post("request_battle_clr", btlclr_json=json.dumps(args))
            self.assertEqual([c["char_id"] for c in result["chara_array"]], [unit])
