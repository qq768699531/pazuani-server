"""v63000 awakening with a duplicate carrying an unfilled grace slot."""

import json

from tests import inventory_fixtures, player_fixtures
from database import core
from database.activities import Activities
from game import definition_edits as admin_definitions
from game import character_definitions, character_inventory, wallet
from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase


class AwakeningSlotTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    def test_quest_card_unlock_at_ten_refreshes_equipped_and_owned_skills(self):
        for serial, level in enumerate((9, 0)):
            unit = character_definitions.stock_character(self.catalog, 9814, serial, db=self.db)
            unit["awake_param"]["lv"] = level
            self.assertTrue(inventory_fixtures.grant(self.db, "1", unit))
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", money=100000)
        self.post("request_equip", equip_tbl_id=0, tbl_id0_id0=9814, tbl_id0_sn0=0)
        def leader():
            return self.post("request_equip_data")["equipData"]["tbl_list"][0]["charaList"][0]
        self.assertEqual(len(leader()["skill"]), 1)
        recipe = dict(char_id=9814, serial_no=0, material=[dict(char_id=9814, serial_no=1)])
        result = self.post("request_awake_synth", synth_json=json.dumps(recipe))["new_param"]
        owned, = [u for u in self.post("request_stock")["stock_array"] if u["char_id"] == 9814]
        for unit in (result, owned, leader()):
            self.assertEqual(unit["awake_param"]["lv"], 10)
            self.assertEqual([s["em_cnattypeid"] for s in unit["skill"]], [109, 126])

    def recruit(self):
        args = dict(area_id=2001, cam_mode=False)
        self.post("request_battleSeq", **args, help_user_id=-1)
        self.post("request_useStamina", **args, use_stamina=-1)
        drop = self.post("request_battle_clr", btlclr_json=json.dumps(args))["chara_array"][0]
        return dict(char_id=drop["char_id"], serial_no=drop["serial_no"])

    def test_catalog_correction_does_not_split_duplicate_materials(self):
        target = self.recruit()
        char = target["char_id"]
        before = admin_definitions.character_detail(self.db, char)
        self.catalog, _ = admin_definitions.update_characters(self.db, [
            {"id": char, "expected": before["revision"], "collection_no": 90000,
             "name": "同一武将・修正後"}])
        for action, slots in (("request_grace_synth", 1), ("request_awake_synth", 2)):
            material = self.recruit()
            self.assertEqual(material["char_id"], char)
            recipe = json.dumps(dict(target, material=[material]))
            unit = self.post(action, synth_json=recipe)["new_param"]
            self.assertEqual(unit["param"]["book_no"], 90000)
            self.assertEqual(unit["grace_num"], slots)
            owned, = [u for u in self.post("request_stock")["stock_array"] if u["char_id"] == char]
            self.assertEqual(owned, unit)

    def test_duplicate_with_orb_only_passes_awakening_and_slots(self):
        from game import grace
        target, material = self.recruit(), self.recruit()
        with core.transaction(self.db, Activities) as tx:
            unit = character_inventory.stock_instance(tx, "1", material["char_id"], material["serial_no"])
            unit.update(grace_num=1, grace=[grace.ability(1, 12)])
            tx.update_character("1", material["char_id"], material["serial_no"], unit)
        recipe = json.dumps(dict(target, material=[material]))
        self.post("request_synth", synth_json=recipe, expected=400)
        result = self.post("request_grace_synth", synth_json=recipe)["new_param"]
        self.assertEqual((result["awake_param"]["lv"], result["grace_num"]), (1, 2))
        self.assertEqual([g["em_grace_id"] for g in result["grace"]], [-1, -1])
        self.post("request_grace_synth", synth_json=recipe, expected=400)

    def test_awakening_with_slotted_duplicate_opens_two_slots(self):
        target, material, extra = [self.recruit() for _ in range(3)]
        first = self.post("request_grace_synth", synth_json=json.dumps(dict(material, material=[extra])))
        self.assertEqual(first["new_param"]["grace_num"], 1)
        self.assertEqual(first["new_param"]["awake_param"]["lv"], 1)
        recipe = json.dumps(dict(target, material=[material]))
        unit = self.post("request_grace_synth", synth_json=recipe)["new_param"]
        self.assertEqual(unit["awake_param"]["lv"], 2)
        self.assertEqual(unit["grace_num"], 2)
        self.assertEqual([g["em_grace_id"] for g in unit["grace"]], [-1, -1])
        stock = self.post("request_stock")["stock_array"]
        remaining, = [row for row in stock if row["char_id"] == target["char_id"]]
        self.assertEqual((remaining["serial_no"], remaining["grace_num"]), (target["serial_no"], 2))
        self.assertEqual(remaining["awake_param"], unit["awake_param"])

    def test_grace_confirmation_caps_awakening_and_charges_the_preview_once(self):
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", money=100000)
        for serial in (0, 1, 2):
            unit = character_definitions.stock_character(self.catalog, 5, serial, db=self.db)
            unit["awake_param"]["lv"] = 49
            self.assertTrue(inventory_fixtures.grant(self.db, "1", unit))
        before = self.post("request_mypage")["user_status"]["ryo"]
        owned = self.post("request_mypage_chara")["stockCharaList"]
        base = next(c for c in owned if c["char_id"] == 5 and c["serial_no"] == 0)
        recipe = json.dumps(dict(char_id=5, serial_no=0, material=[
            dict(char_id=5, serial_no=1), dict(char_id=5, serial_no=2)]))
        response = self.post("request_grace_synth", synth_json=recipe)
        updated = response["new_param"]
        self.assertEqual(updated["grace_num"], 2)
        self.assertEqual(updated["awake_param"]["lv"], 99)
        self.assertTrue(updated["awake_param"]["lv_max"])
        # CalcCompositionMoney uses the full sum, GetAddAwakeLv caps the gain.
        self.assertEqual(response["new_ryo"], before - (49 + 50 + 50) * base["awake_param"]["cost"])
        self.post("request_grace_synth", synth_json=recipe, expected=400)
        self.assertEqual(self.post("request_mypage")["user_status"]["ryo"], response["new_ryo"])

    def test_mixed_awakening_opens_only_the_duplicates_slot_and_charges_both_materials_once(self):
        user = "2"
        character_inventory.acquire_starter(self.db, user, 1, 5, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, user)
        for char, serial in ((5, 1), (788, 0)):
            material = character_definitions.stock_character(self.catalog, char, serial, db=self.db)
            self.assertTrue(inventory_fixtures.grant(self.db, user, material))
        page = self.post("request_mypage_chara", user)
        self.assertIn(dict(chara_id=788, rarity=4), page["awakeRaccoonDog"])
        before = self.post("request_mypage", user)["user_status"]["ryo"]
        self.post("request_equip_data", user)
        self.post("request_evo_item_stock", user)
        recipe = json.dumps(dict(char_id=5, serial_no=0, material=[
            dict(char_id=788, serial_no=0), dict(char_id=5, serial_no=1)]))
        result = self.post("request_grace_synth", user, synth_json=recipe)
        self.assertEqual(result["new_param"]["awake_param"]["lv"], 2)
        self.assertEqual(result["new_param"]["grace_num"], 1)
        self.assertEqual(result["new_ryo"], before - 200)
        self.post("request_grace_synth", user, synth_json=recipe, expected=400)
        owned, = self.post("request_mypage_chara_stockchara", user)["stockCharaList"]
        self.assertEqual(owned, result["new_param"])
        self.assertEqual(self.post("request_mypage", user)["user_status"]["ryo"], before - 200)

    def test_grace_never_spends_a_raccoon_without_a_duplicate_or_after_max_awakening(self):
        for char, serial in ((5, 0), (5, 1), (788, 0)):
            unit = character_definitions.stock_character(self.catalog, char, serial, db=self.db)
            if (char, serial) == (5, 0):
                unit["awake_param"].update(lv=99, lv_max=True)
            self.assertTrue(inventory_fixtures.grant(self.db, "1", unit))
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", money=100000)
        before = self.post("request_mypage")["user_status"]["ryo"], self.post("request_stock")
        raccoon = dict(char_id=788, serial_no=0)
        duplicate = dict(char_id=5, serial_no=1)
        for char, materials in ((1, [raccoon]), (5, [duplicate, raccoon])):
            recipe = json.dumps(dict(char_id=char, serial_no=0, material=materials))
            self.post("request_grace_synth", synth_json=recipe, expected=400)
        self.assertEqual((self.post("request_mypage")["user_status"]["ryo"], self.post("request_stock")), before)

    def test_awakening_page_refreshes_equipped_starter_and_stock_after_opening_a_slot(self):
        user = "2"
        character_inventory.acquire_starter(self.db, user, 1, 5, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, user)
        material = character_definitions.stock_character(self.catalog, 5, 1, db=self.db)
        self.assertTrue(inventory_fixtures.grant(self.db, user, material))
        self.post("request_mypage_chara", user)
        before = self.post("request_mypage", user)["user_status"]["ryo"]
        self.post("request_equip_data", user)
        self.post("request_evo_item_stock", user)
        recipe = dict(char_id=5, serial_no=0, material=[dict(char_id=5, serial_no=1)])
        response = self.post("request_grace_synth", user, synth_json=json.dumps(recipe))
        self.assertEqual(response["new_param"]["awake_param"]["lv"], 1)
        self.assertEqual(response["new_param"]["grace_num"], 1)
        self.assertEqual(response["new_ryo"], before - 100)
        self.post("request_awake_event_reward", user)
        team = self.post("request_equip_data", user)["equipData"]["tbl_list"][0]
        owned, = self.post("request_mypage_chara_stockchara", user)["stockCharaList"]
        self.assertEqual(self.post("request_num_stock_chara", user)["num"], 1)
        self.assertEqual(self.post("request_mypage", user)["user_status"]["ryo"], before - 100)
        self.assertEqual(owned, response["new_param"])
        self.assertEqual(team["charaList"][0]["awake_param"]["lv"], 1)
