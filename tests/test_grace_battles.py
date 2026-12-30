"""Signed Grace Road requests on the production definition set."""
from game.player import usable_item_count
from game import character_inventory
import json
from unittest.mock import patch

from tests import player_fixtures
from database import core
from database.activities import Activities
from database.character import CharacterInventoryTransaction
from game import server_clock
from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase


class GraceRoadTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    def test_android_grace_banner_opens_first_campaign_row_and_shows_this_cycle(self):
        view = self.post("request_mypage_stage", cam_mode=True, adv_event_mode=False)
        first = view["stage_array"][0]
        self.assertEqual(first["mode_grace"], 1)
        self.assertFalse(first["used_key_num"])
        self.assertIn("加護", first["stage_name"])
        for panel in ("grace_road_info", "survival_info"):
            self.assertEqual(view[panel]["cam_end_date"], server_clock.week_end())
            self.assertLess(view[panel]["start_date"], view[panel]["end_date"])
        self.assertEqual(first["cam_end_date"], view["grace_road_info"]["cam_end_date"])

    def areas(self):
        view = self.post("request_mypage_stage", cam_mode=True, adv_event_mode=False)
        self.assertIsNotNone(view["grace_road_info"])
        stage, = [s for s in view["stage_array"] if s["mode_grace"]]
        return self.post("request_mypage_area", stage_id=stage["stage_id"], cam_mode=True)["area_array"]

    def test_campaign_only_unlocks_after_paid_clear(self):
        self.assertIsNone(self.post("request_mypage_stage", cam_mode=False,
                                    adv_event_mode=False)["grace_road_info"])
        first, = self.areas()
        area = first["area_id"]
        args = dict(area_id=area, cam_mode=True)
        self.post("request_mypage_battle_start", area_id=area + 1, cam_mode=True, expected=400)
        self.post("request_mypage_battle_start", area_id=area, cam_mode=False, expected=400)
        self.post("request_adv_part_data", adv_part_id=0, area_id=area)
        self.post("request_mypage_battle_start", **args)
        seq = self.post("request_battleSeq", **args, help_user_id=-1)
        self.assertEqual(len(seq["battle_sequence"]), first["num_battle"])
        self.post("request_battle_clr", btlclr_json=json.dumps(args), expected=400)
        self.assertEqual(self.areas(), [first])
        self.post("request_useStamina", **args, use_stamina=-1)
        result = self.post("request_battle_clr", btlclr_json=json.dumps(args))
        self.assertEqual(result["grace_array"], [])
        self.post("request_battle_clr", btlclr_json=json.dumps(args), expected=400)
        self.assertEqual([a["clr_flag"] for a in self.areas()], [1, 0])

    def test_gold_flower_road_has_a_separate_timer_and_rare_high_rank_orbs(self):
        def events():
            return self.post("request_mypage_stage", cam_mode=True, adv_event_mode=False)["stage_array"]

        regular, *others = events()
        self.assertEqual(regular["stage_name"], "加護の道")
        stage, = [s for s in others if s["stage_name"] == "加護の花道"]
        self.assertEqual((stage["used_key_type"], stage["used_key_num"]), (3, 1))
        stage_id = stage["stage_id"]
        self.assertEqual(self.post("request_unlock_keybattle", val00=stage_id)["iResultNo"], 1)
        self.post("request_mypage_area", stage_id=stage_id, cam_mode=True, expected=400)
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", 27, "金ダルマの鍵", 2, 182)
        for _ in range(2):
            self.assertEqual(self.post("request_unlock_keybattle", val00=stage_id)["iResultNo"], 0)
        with core.transaction(self.db, Activities) as tx:
            self.assertEqual(usable_item_count(tx, "1", 27), 1)
        opened, = [s for s in events() if s["stage_id"] == stage_id]
        self.assertEqual(opened["used_key_num"], 0)
        area, = self.post("request_mypage_area", stage_id=stage_id, cam_mode=True)["area_array"]
        args = dict(area_id=area["area_id"], cam_mode=True)
        self.post("request_adv_part_data", adv_part_id=0, area_id=args["area_id"])
        with patch("game.battle_drops.secrets.randbelow", return_value=0):
            self.post("request_battleSeq", **args, help_user_id=-1)
            self.post("request_useStamina", **args, use_stamina=-1)
            with patch("game.server_clock.unix_seconds", return_value=opened["cam_end_date"]):
                result = self.post("request_battle_clr", btlclr_json=json.dumps(args))
                self.assertGreaterEqual(result["chara_array"][0]["grace"][0]["em_rarity"], 11)
                self.post("request_battleSeq", **args, help_user_id=-1, expected=400)
                self.post("request_battle_clr", btlclr_json=json.dumps(args), expected=400)

    def test_expired_flower_preview_cannot_start_or_recover_a_battle(self):
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", 27, "金ダルマの鍵", 1, 182)
        self.assertEqual(self.post("request_unlock_keybattle", val00=651)["iResultNo"], 0)
        args = dict(area_id=65101, cam_mode=True)
        seq = self.post("request_battleSeq", **args, help_user_id=-1)
        key = dict(return_key=seq["return_key"])
        self.assertTrue(self.post("request_battle_return_check", **key)["battle"])
        with patch("game.server_clock.unix_seconds", return_value=server_clock.unix_seconds() + 1801):
            self.assertFalse(self.post("request_battle_return_check", **key)["battle"])
            self.post("request_useStamina", **args, use_stamina=-1, expected=400)
            self.post("request_adv_part_data", adv_part_id=0, area_id=65101, http=404)
            self.post("request_battle_clr", btlclr_json=json.dumps(args), expected=400)

    def test_leader_can_select_exactly_one_rolled_blessing(self):
        with core.transaction(self.db, CharacterInventoryTransaction) as tx:
            leader = character_inventory.stock_instance(tx, "1", 1, 0)
            leader.update(grace_num=1)
            tx.update_character("1", 1, 0, leader)
        args = dict(area_id=self.areas()[0]["area_id"], cam_mode=True)
        with patch("game.battle_drops.secrets.randbelow", return_value=0):
            self.post("request_battleSeq", **args, help_user_id=-1)
            self.post("request_useStamina", **args, use_stamina=-1)
            options = self.post("request_battle_clr", btlclr_json=json.dumps(args))["grace_array"]
        self.assertTrue(options)
        self.assertTrue(all(g["em_name"] and g["em_explain"] for g in options))
        request = dict(chara_id=1, chara_serial_no=0, grace_id_array=json.dumps([options[0]["em_grace_id"]]))
        self.post("request_grace_equip", **request)
        request["grace_id_array"] = "[9999999]"
        self.post("request_grace_equip", **request, expected=400)
        with core.transaction(self.db, CharacterInventoryTransaction, write=False) as tx:
            self.assertEqual(character_inventory.stock_instance(tx, "1", 1, 0)["grace"], options[:1])

    def test_changing_formation_invalidates_only_the_unpaid_sequence(self):
        args = dict(area_id=self.areas()[0]["area_id"], cam_mode=True)
        with patch("game.battle_drops.secrets.randbelow", return_value=0):
            self.post("request_battleSeq", **args, help_user_id=-1)
        self.post("request_useStamina", **args, use_stamina=-1)
        fox, = self.post("request_battle_clr", btlclr_json=json.dumps(args))["chara_array"]
        self.post("request_equip", equip_tbl_id=0, tbl_id0_id0=fox["char_id"], tbl_id0_sn0=fox["serial_no"])
        old = self.post("request_battleSeq", **args, help_user_id=-1)
        self.post("request_equip", equip_tbl_id=0, tbl_id0_id0=1, tbl_id0_sn0=0)
        self.post("request_useStamina", **args, use_stamina=-1, expected=400)
        self.assertFalse(self.post("request_battle_return_check", return_key=old["return_key"])["battle"])
        new = self.post("request_battleSeq", **args, help_user_id=-1)
        self.assertNotEqual(old["return_key"], new["return_key"])
        self.assertEqual(old["battle_sequence"], new["battle_sequence"])
        self.post("request_useStamina", **args, use_stamina=-1)
        self.post("request_equip", equip_tbl_id=0, tbl_id0_id0=fox["char_id"], tbl_id0_sn0=fox["serial_no"])
        self.assertTrue(self.post("request_battle_return_check", return_key=new["return_key"])["battle"])
        self.assertEqual(self.post("request_battle_clr", btlclr_json=json.dumps(args))["clr_num"], 2)

    def test_fox_species_and_grace_capability_are_real_catalog_entries(self):
        for i, color in enumerate("銀金黒"):
            unit = self.catalog[4039 + i]
            param = unit["param"]
            self.assertEqual(unit["model_id"], 8529 + i)
            self.assertEqual(unit["star_level"], 5 + i)
            self.assertEqual(param["em_name"], color + "きつね(加護宝珠合成用)")
            self.assertEqual(param["book_no"], 5563 + i)
            self.assertEqual(param["em_attribute"], 3 if i else 4)
        for key in (1, 5, 9, 21, 25, 29, 33, 37):
            self.assertEqual(self.catalog[key]["param"]["em_grace_max"], 2)

    def test_fox_drop_retains_its_orb_in_stock_until_synthesis(self):
        args = dict(area_id=self.areas()[0]["area_id"], cam_mode=True)
        with patch("game.battle_drops.secrets.randbelow", return_value=0):
            seq = self.post("request_battleSeq", **args, help_user_id=-1)
        self.assertEqual(seq["battle_sequence"][-1]["drop_array"][0]["val1"], 4039)
        self.post("request_useStamina", **args, use_stamina=-1)
        fox, = self.post("request_battle_clr", btlclr_json=json.dumps(args))["chara_array"]
        self.assertEqual((fox["char_id"], fox["grace_num"]), (4039, 1))
        orb, = fox["grace"]
        owned, = [u for u in self.post("request_stock")["stock_array"] if u["char_id"] == 4039]
        self.assertEqual(owned["grace"], [orb])
        self.assertGreater(orb["em_grace_id"], 0)

    def test_new_save_synthesizes_duplicate_then_transfers_a_fox_orb_once(self):
        def clear(area, campaign):
            data = dict(area_id=area, cam_mode=campaign)
            self.post("request_battleSeq", **data, help_user_id=-1)
            self.post("request_useStamina", **data, use_stamina=-1)
            return self.post("request_battle_clr", btlclr_json=json.dumps(data))["chara_array"][0]

        first, second = clear(2001, False), clear(2001, False)
        base = dict(char_id=first["char_id"], serial_no=first["serial_no"])
        material = dict(char_id=second["char_id"], serial_no=second["serial_no"])
        result = self.post("request_grace_synth", synth_json=json.dumps(dict(base, material=[material])))
        self.assertEqual(result["new_param"]["grace_num"], 1)
        with patch("game.battle_drops.secrets.randbelow", return_value=0):
            fox = clear(self.areas()[0]["area_id"], True)
        data = dict(chara_id=base["char_id"], chara_serial_no=base["serial_no"],
                    fox_chara_id1=fox["char_id"], fox_chara_serial_no1=fox["serial_no"],
                    fox_chara_id2=-1, fox_chara_serial_no2=-1,
                    grace_id_array=json.dumps([fox["grace"][0]["em_grace_id"]]))
        self.post("request_grace_hoju_synthesis", **data)
        self.post("request_grace_hoju_synthesis", **data, expected=400)
        stock = self.post("request_stock")["stock_array"]
        upgraded, = [u for u in stock if u["char_id"] == first["char_id"]]
        self.assertEqual(upgraded["grace"], fox["grace"])
        self.assertNotIn(fox["char_id"], [u["char_id"] for u in stock])
