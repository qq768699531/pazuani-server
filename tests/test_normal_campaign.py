"""Shipped ordinary campaign, using the actual MySQL seed and published routes."""

import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import database.player
from game import character_definitions, character_inventory
from tests.mysql_instance import test_db
from tests.test_simulated_routes import SignedRequestCase


class NormalCampaignTests(SignedRequestCase):
    def setUp(self):
        # Keep all seed definitions, including rarities, exactly as shipped.
        self.db = test_db(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = (b"local-cipher", b"local-signature", 63000)
        self.placeholder_defaults = False
        self.catalog = character_definitions.load(self.db)
        character_inventory.acquire_starter(self.db, "7", 0, 1, self.catalog)
        character_inventory.acquire_starter(self.db, "2", 1, 5, self.catalog)
        database.player.mark_tutorial_complete(self.db, "7")

    def request(self, action, **fields):
        return self.post("request_" + action, "7", **fields)

    def stages(self, **fields):
        return self.request("mypage_stage", cam_mode=False, adv_event_mode=False, **fields)

    def areas(self, stage):
        return self.request("mypage_area", stage_id=stage, cam_mode=False)["area_array"]

    def clear(self, area):
        self.request("useStamina", area_id=area, cam_mode=False, use_stamina=-1)
        return self.request("battle_clr", btlclr_json=json.dumps({"area_id": area}),
                            b_survival=0, b_sugoroku=0, sugoroku_id=0,
                            puzzle_mission_clear_num=0, medal_boost_rate=1)

    def materials(self):
        return {r["evo_item_id"]: r["evo_item_num"] for r in self.request("evo_item_stock")["item_array"]}

    def test_operator_schedule_cannot_shadow_an_event_settlement_area(self):
        schedule = Path("src/game/normal_campaign.json")
        first = json.loads(schedule.read_text(encoding="utf-8"))[0]
        custom = self.db.runtime / "battle_v63000.json"
        for key in (62001, 62004, 63004, 63101, 63201, 64001, 64603):
            with self.subTest(area=key):
                custom.write_text(json.dumps([dict(first, area_id=key)]), encoding="utf-8")
                self.stages(expected=400)

    def test_replaying_first_area_restocks_materials_and_recruits_the_seed_unit(self):
        self.assertEqual(self.materials(), {})
        for count in (1, 2):
            seq = self.request("battleSeq", area_id=2001, cam_mode=False, help_user_id=0)
            self.assertEqual([d["val1"] for w in seq["battle_sequence"] for d in w["drop_array"]],
                             [21, 1001, 1011])
            clear = self.clear(2001)
            self.assertEqual(self.materials(), {1001: count, 1011: count})
            self.assertEqual([item["evolveitem_name"] for item in clear["evo_item_array"]], ["炎丸薬", "嵐丸薬"])
            unit, = clear["chara_array"]
            self.assertEqual(unit["char_id"], 21)
            param = unit["param"]
            self.assertEqual((param["em_name"], param["em_hpmini"], param["em_atmini"], param["em_remini"]),
                             ("熱血足軽", 27, 18, 12))

    def test_new_save_has_an_unlocked_ordinary_campaign(self):
        stage, = self.stages()["stage_array"]
        self.assertEqual((stage["stage_id"], stage["stage_name"], stage["adv_part_id"]), (201, "覇王の道", 0))
        area, = self.areas(201)
        self.assertEqual((area["area_id"], area["area_consumption"]), (2001, 2))
        self.request("battleSeq", area_id=2002, cam_mode=False, help_user_id=0, expected=400)
        self.request("battleSeq", area_id=1, cam_mode=False, help_user_id=0, expected=400)
        self.assertEqual(self.request("mypage")["user_status"]["stamina"], 20)

    def test_parallel_story_lookup_only_reports_explicit_unlocked_eventless_area(self):
        args = dict(adv_part_id=0, area_id=2001)
        self.assertEqual(self.request("adv_part_data", **args), dict(
            advPartId=0, area_id=2001, top_event_id=0, start_event_id=0, end_event_id=0, home_event_id=0))
        for area in (1, 2002, 9999):
            self.request("adv_part_data", adv_part_id=0, area_id=area, http=404)
        self.post("request_adv_part_data", "2", **args, http=404)
        path = self.db.runtime / "battle_v63000.json"
        path.write_text("[]", encoding="utf-8")
        self.stages(expected=400)
        self.request("adv_part_data", **args, http=404)
        self.assertEqual(self.request("mypage")["user_status"]["stamina"], 20)

    def test_full_ordinary_route_unlocks_in_order_and_uses_campaign_enemies(self):
        for number in range(12):
            area_id = 2001 + number
            stage_id = 201 + number // 3
            with self.subTest(area=area_id):
                stage = self.stages()["stage_array"][-1]
                self.assertEqual((stage["stage_id"], stage["clr_flag"]), (stage_id, 0))
                area = self.areas(stage_id)[-1]
                self.assertEqual(area["area_id"], area_id)
                args = dict(area_id=area_id, cam_mode=False)
                preview = self.request("mypage_battle_start", **args)["area_param"]
                self.assertEqual(preview["area_consumption"], 2 + number // 3)
                event = self.request("adv_part_data", adv_part_id=stage["adv_part_id"], area_id=area_id)
                self.assertEqual((event["area_id"], event["start_event_id"]), (area_id, 0))
                # Exercise all configured recruits as well as the guaranteed materials.
                with patch("game.battle_drops.secrets") as random:
                    random.randbelow.return_value = 0
                    seq = self.request("battleSeq", **args, help_user_id=0)
                enemies = [wave["slot_array"][0] for wave in seq["battle_sequence"]]
                self.assertEqual([unit["chara_id"] for unit in enemies],
                                 [wave["target_id"] for wave in preview["battle_array"]])
                if number == 0:
                    self.assertEqual([unit["param"]["em_name"] for unit in enemies],
                                     ["熱血足軽", "冷血足軽", "旋風足軽"])
                    self.assertEqual(preview["battle_array"][0]["drop_drm"], 1.0)
                    self.assertEqual([(e["param"]["em_hpnow"], e["param"]["em_atmini"]) for e in enemies],
                                     [(27, 16), (26, 16), (25, 16)])
                if area_id in (2002, 2004, 2007):
                    recruits = [d for wave in seq["battle_sequence"] for d in wave["drop_array"] if d["val2"] == 1]
                    self.assertEqual([(d["val1"], d["type"]) for d in recruits], {
                        2002: [(83, 2), (87, 2), (91, 2)], 2004: [(67, 2)], 2007: [(71, 2)]}[area_id])
                if number == 11:
                    self.assertEqual(stage["stage_name"], "凌駕する紅蓮")
                    self.assertEqual(enemies[-1]["param"]["em_name"], "武田信玄")
                    self.assertEqual(enemies[-1]["chara_id"], 142)
                    self.assertEqual(enemies[-1]["param"]["em_hpmax"], 315)
                for unit in enemies:
                    self.assertIn(unit["em_startcnt"], (2, 3))
                    self.assertEqual(unit["param"]["atk_num"], 1)
                    self.assertLess(unit["param"]["em_def"], 100)
                clear = self.clear(area_id)
                self.assertEqual(len(clear["evo_item_array"]),
                                 sum(wave["drop_item"] for wave in preview["battle_array"]))
                if number == 0:
                    self.assertEqual([unit["char_id"] for unit in clear["chara_array"]], [21])
                self.assertGreater(clear["get_money"], 0)
                self.assertGreater(clear["get_exp"], 0)
        self.assertEqual([stage["clr_flag"] for stage in self.stages()["stage_array"]], [1, 1, 1, 1])
        self.assertEqual(self.materials(), {base + n: 1 for base in (1000, 1010, 1020) for n in range(1, 8)})
