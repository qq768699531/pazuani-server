"""Timed cat encounters and reinforcement through the signed v63000 requests."""

import json
from unittest.mock import patch

from database import core
from database.activities import Activities
from tests import inventory_fixtures
from game import character_definitions, character_inventory, commander_state
from tools import restore_characters
from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase
from tests.test_weekday_battles import MONDAY


OPEN = MONDAY + 11 * 3600


class CatBattleTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    def stages(self):
        return self.post("request_mypage_stage", cam_mode=True, adv_event_mode=False)["stage_array"]

    def reserve_gold_stamina(self):
        with core.transaction(self.db, Activities) as tx:
            commander_state.edit_progress(tx, "1", dict(experience="0", stamina=20, bp=tx.read("1")[2]),
                                          {"stamina"})

    def pay_gold_stamina(self):
        with core.transaction(self.db, Activities, write=False) as tx:
            self.assertEqual(tx.read("1")[0], 20)
        self.post("request_useStamina", use_stamina=20, area_id=66002, cam_mode=True)
        with core.transaction(self.db, Activities, write=False) as tx:
            self.assertEqual(tx.read("1")[0], 0)

    @patch("game.server_clock.unix_seconds", return_value=OPEN)
    def test_initial_stamina_cannot_enter_gold_area(self, clock):
        with core.transaction(self.db, Activities, write=False) as tx:
            self.assertEqual(tx.read("1")[0], 15)
        self.post("request_battleSeq", area_id=66002, cam_mode=True, help_user_id=-1, expected=400)
        with core.transaction(self.db, Activities, write=False) as tx:
            self.assertEqual(tx.read("1")[0], 15)

    @patch("game.server_clock.unix_seconds", return_value=OPEN - 1)
    def test_hourly_window_home_indicator_and_independent_events(self, clock):
        other = self.stages()
        self.assertNotIn(660, [s["stage_id"] for s in other])
        self.assertEqual(self.post("request_home_param", vc="63000")["neko"], 0)
        clock.return_value = OPEN
        active = self.stages()
        self.assertEqual([s for s in active if s["stage_id"] != 660], other)
        self.assertEqual(self.post("request_home_param", vc="63000")["neko"], 1)
        event, = (s for s in active if s["stage_id"] == 660)
        self.assertEqual((event["stage_name"], event["cam_end_date"], event["used_key_type"]),
                         ("怪奇！ねこ大発生！", OPEN + 3600, 0))
        areas = self.post("request_mypage_area", stage_id=660, cam_mode=True)["area_array"]
        self.assertEqual([(a["area_id"], a["area_consumption"], a["num_battle"]) for a in areas],
                         [(66001, 10, 5), (66002, 20, 5)])
        with patch.dict(self.catalog[424]["param"], book_no=380):
            self.assertEqual(self.stages(), other)
            self.assertEqual(self.post("request_home_param", vc="63000")["neko"], 0)
            self.post("request_mypage_area", stage_id=660, cam_mode=True, expected=400)
        args = dict(area_id=66001, cam_mode=True)
        self.post("request_mypage_battle_start", area_id=66001, cam_mode=False, expected=400)
        seq = self.post("request_battleSeq", help_user_id=-1, **args)
        clock.return_value += 3600
        self.assertEqual(self.stages(), other)
        self.assertEqual(self.post("request_home_param", vc="63000")["neko"], 0)
        self.assertFalse(self.post("request_battle_return_check", return_key=seq["return_key"])["battle"])
        self.post("request_useStamina", use_stamina=-1, expected=400, **args)
        self.post("request_mypage_area", stage_id=660, cam_mode=True, expected=400)
        self.post("request_battleSeq", help_user_id=-1, expected=400, **args)
        clock.return_value = OPEN + 86400
        self.assertIn(660, [s["stage_id"] for s in self.stages()])

    @patch("game.server_clock.unix_seconds", return_value=OPEN + 3599)
    def test_terminal_formations_and_paid_clear_after_end(self, clock):
        self.reserve_gold_stamina()
        bosses = (
            [(426, 3, 12873, 251, 4, 2), (425, 4, 4873, 171, 3, 2)],
            [(424, 3, 51391, 580, 4, 2), (426, 3, 15955, 640, 3, 2), (425, 4, 5955, 390, 2, 2)])
        for area, expected in enumerate(bosses, 66001):
            args = dict(area_id=area, cam_mode=True)
            self.post("request_adv_part_data", area_id=area, adv_part_id=0)
            preview = self.post("request_mypage_battle_start", **args)["area_param"]
            self.assertEqual(preview["battle_array"][-1]["em_nummax"], len(expected))
            with patch("game.battle_drops.secrets.randbelow", return_value=0):
                seq = self.post("request_battleSeq", help_user_id=-1, **args)
            waves = seq["battle_sequence"]
            self.assertEqual(len(waves), 5)
            self.assertEqual([(s["chara_id"], s["param"]["em_attribute"], s["param"]["em_hpmini"],
                               s["param"]["em_atmini"], s["em_startcnt"], s["param"]["em_cnt"])
                              for s in waves[-1]["slot_array"]], expected)
        self.pay_gold_stamina()
        clock.return_value += 1
        self.assertTrue(self.post("request_battle_return_check", return_key=seq["return_key"])["battle"])
        self.assertEqual(self.post("request_battleSeq", help_user_id=-1, **args), seq)
        result = self.post("request_battle_clr", btlclr_json=json.dumps(args))
        enemies = [slot["param"] for wave in waves for slot in wave["slot_array"]]
        self.assertEqual(sum(p["em_money"] for p in enemies), result["get_money"])
        self.assertEqual(sum(p["em_exp"] for p in enemies), result["get_exp"])
        self.assertEqual([u["char_id"] for u in result["chara_array"]], [425, 426, 425, 426, 424])
        self.post("request_battle_clr", btlclr_json=json.dumps(args), expected=400)
        self.assertEqual(self.catalog[424]["param"]["em_cnat"]["em_cnatname"], "商売の達人LV2")
        self.assertEqual(self.catalog[424]["param"]["em_hpmini"], 1200)
        found = {r["param"]["em_id"]: r["param"] for r in self.post("request_dukan")["chara_array"]}
        for slot, (key, book, star) in zip(waves[-1]["slot_array"], ((424, 210, 6), (426, 209, 5), (425, 208, 4))):
            reward = next(u["param"] for u in result["chara_array"] if u["char_id"] == key)
            for param in (slot["param"], reward, found[key], self.post("request_CharaParameter", em_id=key)):
                self.assertEqual((param["book_no"], param["rarity_id"]), (book, star + 100))
            self.assertEqual(self.catalog[key]["param"]["rarity_id"], star)

    @patch("game.server_clock.unix_seconds", return_value=OPEN)
    def test_recruit_skills_stack_only_their_increment_for_daruma(self, clock):
        members = (148, 149, 175)
        for key in members:
            inventory_fixtures.grant(self.db, "1", character_definitions.stock_character(self.catalog, key, db=self.db))
        self.post("request_equip", equip_tbl_id=0, tbl_id0_id0=148, tbl_id0_sn0=0,
                  tbl_id0_id1=149, tbl_id0_sn1=0, tbl_id0_id2=175, tbl_id0_sn2=0)
        args = dict(area_id=66001, cam_mode=True)
        preview = self.post("request_mypage_battle_start", **args)["area_param"]
        self.assertEqual({w["drop_drm"] for w in preview["battle_array"]}, {0.65})
        with patch("game.battle_drops.secrets.randbelow", side_effect=[64, 65, 49, 60, 99]):
            seq = self.post("request_battleSeq", **args, help_user_id=-1)
        self.assertEqual([len(w["drop_array"]) for w in seq["battle_sequence"]], [1, 0, 1, 1, 0])
        for level, key in enumerate(members, 1):
            effect = restore_characters.skill_effect(dict(name="登用の達人", level=level))
            expected = (100 + 5 * level) / 100
            self.assertEqual(effect["em_cnat_dropdaruma"], expected)
            self.assertEqual(self.catalog[key]["param"]["em_cnat"]["em_cnat_dropdaruma"], expected)

    @patch("game.server_clock.unix_seconds", return_value=OPEN)
    @patch("game.character_synthesis.randbelow", lambda _: 99)
    def test_material_preview_and_actual_experience_with_same_element_bonus(self, clock):
        self.reserve_gold_stamina()
        args = dict(area_id=66002, cam_mode=True)
        with patch("game.battle_drops.secrets.randbelow", return_value=0):
            self.post("request_battleSeq", help_user_id=-1, **args)
        self.pay_gold_stamina()
        clear = self.post("request_battle_clr", btlclr_json=json.dumps(args))
        copies = {u["char_id"]: u["serial_no"] for u in clear["chara_array"]}
        for key in (16, 4):
            inventory_fixtures.grant(self.db, "1", character_definitions.stock_character(self.catalog, key, db=self.db))
        clock.return_value += 3600
        rates = {r["rarity_id"]: r for r in self.post("request_lvup_param")["rarity"]}
        screen = {u["char_id"]: u["param"] for u in self.post("request_mypage_chara")["stockCharaList"]}
        stock = {u["char_id"]: u["param"] for u in self.post("request_stock")["stock_array"]}
        stored = {u["char_id"]: u["param"] for u in character_inventory.stock(self.db, "1")}
        total = 0
        for key, base in ((4, 1350), (425, 3000), (426, 9000), (424, 27000)):
            star = stored[key]["rarity_id"]
            self.assertEqual(star, self.catalog[key]["star_id"])
            self.assertEqual(screen[key]["rarity_id"], stock[key]["rarity_id"])
            self.assertEqual(stock[key]["rarity_id"], star if key == 4 else star + 100)
            rate = rates[screen[key]["rarity_id"]]
            self.assertEqual((rate["em_base_exp"], rate["rarity_name"]), (base, rates[star]["rarity_name"]))
            body = dict(char_id=16, serial_no=0, material=[dict(char_id=key, serial_no=copies.get(key, 0))])
            updated = self.post("request_synth", synth_json=json.dumps(body))["new_param"]
            total += int(base * 1.5) if key in (426, 424) else base
            self.assertEqual(updated["exp"], total)
