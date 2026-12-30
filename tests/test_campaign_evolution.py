"""New game through first fire evolution. No injected progress, wallet or rewards."""

import json
import tempfile
from unittest.mock import patch

import database.player
from admin import definitions as admin_definitions
from game import character_definitions, gacha, server_clock, tutorial_catalog
from tests.mysql_instance import test_db
from tests.test_simulated_routes import SignedRequestCase


class CampaignEvolutionTests(SignedRequestCase):
    placeholder_defaults = False

    def setUp(self):
        self.db = test_db(self.enterContext(tempfile.TemporaryDirectory()))
        database.player.initialize_saves(self.db)
        self.config = (b"local-cipher", b"local-signature", 63000)
        self.catalog = character_definitions.load(self.db)
        self.tutorial_definitions = tutorial_catalog.load(self.db, self.catalog)

    def clear(self, area):
        if area != 1:
            self.post("request_battleSeq", cam_mode=False, area_id=area, help_user_id=0)
        self.post("request_useStamina", cam_mode=False, area_id=area, use_stamina=-1)
        return self.post("request_battle_clr", btlclr_json=json.dumps({"area_id": area}),
                         b_survival=2 if area == 1 else 0, b_sugoroku=0, sugoroku_id=0,
                         puzzle_mission_clear_num=0, medal_boost_rate=1.0)

    def reinforce(self, target, *materials):
        def identity(unit):
            return dict(char_id=unit["char_id"], serial_no=unit["serial_no"])

        body = dict(identity(target), material=[identity(unit) for unit in materials])
        result = self.post("request_synth", synth_json=json.dumps(body))["new_param"]
        self.assertGreater(result["exp"], target["exp"])
        return result

    def materials(self):
        stock = self.post("request_evo_item_stock")["item_array"]
        return {item["evo_item_id"]: item["evo_item_num"] for item in stock if item["evo_item_num"]}

    def evolve(self, starter, preview, **options):
        materials = [dict(item_type=m["item_type"], item_id=m["item_id"], item_sn=m["sn"])
                     for m in preview["material_array"]]
        return self.post("request_evo_compo", src_id=starter["char_id"], src_sn=starter["serial_no"],
                         dst_id=preview["evo_chara_id"], material_array=json.dumps(materials), **options)

    def complete_tutorial(self):
        self.post("request_savedata_create", character_id=0, inviteCode="")
        self.post("request_set_adv_part_play_flag", adv_part_id=1, event_type=1)
        self.post("request_new_tutorial", cam_mode=False)
        self.clear(1)
        self.post("request_set_adv_part_play_flag", adv_part_id=1, event_type=2)
        self.post("request_tutorial_clear")

    def test_powerup_of_black_scroll_draw_uses_current_special_like_stock(self):
        gacha.initialize(self.db)
        gacha.seed_guide_pools(self.db, self.catalog, startup=True)
        self.complete_tutorial()
        recruit, = self.post("request_campaign_gacha", gacha_id=24)["chara_array"]
        char = recruit["char_id"]
        current_type = 2 if recruit["param"]["em_spat"]["em_geo"] == 1 else 1
        before = admin_definitions.character_detail(self.db, char)
        self.catalog, _ = admin_definitions.update_characters(self.db, [
            {"id": char, "expected": before["revision"], "special": {"em_geo": current_type}}])
        material, = self.clear(2001)["chara_array"]
        powered = self.reinforce(recruit, material)
        stock = self.post("request_stock", session_id="resumed")["stock_array"]
        owned, = [unit for unit in stock if unit["char_id"] == char]
        self.assertEqual(owned["param"]["em_spat"]["em_geo"], current_type)
        self.assertEqual(powered["param"]["em_spat"], owned["param"]["em_spat"])

    @patch("game.character_synthesis.randbelow", lambda _: 99)
    def test_starter_evolves_with_only_guaranteed_campaign_drops(self):
        self.complete_tutorial()
        starter, = self.post("request_stock")["stock_array"]
        self.assertEqual((starter["char_id"], starter["lv"]), (1, 1))
        self.assertEqual(self.post("request_evo_item_stock")["item_array"], [])

        # Three separate groups of five guaranteed recruits. All intermediates
        # stay below their cap, and the starter consumes all three in one batch.
        materials = []
        # Wait a day between groups so the higher original costs come from natural recovery.
        start = server_clock.unix_seconds()
        clock = self.enterContext(patch("game.server_clock.unix_seconds", return_value=start))
        for _ in range(3):
            clock.return_value += 86400
            trained, = self.clear(2001)["chara_array"]
            for _ in range(4):
                recruit, = self.clear(2001)["chara_array"]
                self.assertEqual(recruit["char_id"], 21)
                trained = self.reinforce(recruit, trained)
            self.assertEqual(trained["exp"], 1218)
            materials.append(trained)
        starter = self.reinforce(starter, *materials)
        self.assertEqual((starter["lv"], starter["exp"]), (20, 5719))
        missing = self.post("request_evo_chara_id", em_id=1, awake_lv=0)
        before = self.materials(), self.post("request_update_money")
        self.assertEqual(before[0], {1001: 15, 1011: 15})
        self.evolve(starter, missing, expected=400)
        self.assertEqual((self.materials(), self.post("request_update_money")), before)

        clock.return_value += 86400
        self.clear(2002)
        self.clear(2003)
        preview = self.post("request_evo_chara_id", em_id=1, awake_lv=0)
        self.assertEqual(preview["evo_chara_id"], 2)
        self.assertEqual([(m["item_id"], m["num"]) for m in preview["material_array"]],
                         [(1001, 15), (1002, 1)])
        money = self.post("request_update_money")["money"]
        self.assertEqual(self.evolve(starter, preview)["ryo"], money - 100)
        self.assertEqual(self.post("request_update_money")["money"], money - 100)
        self.assertEqual(self.materials(), {1001: 14, 1011: 15, 1021: 1})
        stock = self.post("request_stock")["stock_array"]
        self.assertFalse(any(c["char_id"] in (1, 21) for c in stock))
        evolved, = [c for c in stock if c["char_id"] == 2]
        self.assertEqual(evolved["lv"], 1)
        lead = self.post("request_equip_data")["equipData"]["tbl_list"][0]["charaList"][0]
        self.assertEqual((lead["char_id"], lead["serial_no"]), (2, evolved["serial_no"]))
        self.assertIn({"em_id": 2}, self.post("request_evo_chara")["em_id_array"])
