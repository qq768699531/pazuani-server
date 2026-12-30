"""Integration of the bundled campaign, starter and growth inventory."""
from types import SimpleNamespace
import json
import database.player
from game import character_definitions, character_inventory
from admin import campaigns
from tests.test_simulated_routes import SignedRequestCase


class CampaignInventoryTests(SignedRequestCase):
    def setUp(self):
        super().setUp()
        self.placeholder_defaults = False
        self.catalog = character_definitions.load(self.db)
        character_inventory.acquire_starter(self.db, "8", 0, 1, self.catalog)
        database.player.mark_tutorial_complete(self.db, "8")

    def test_fresh_material_catalog_matches_starter_recipes_without_granting_inventory(self):
        definitions = campaigns.gifts(SimpleNamespace(db=self.db, character_catalog=self.catalog))["materials"]
        names = {row["name"]: row["icon"] for row in definitions}
        self.assertEqual(len(names), 35)
        self.assertEqual((names["炎丸薬"], names["嵐の枝"], names["氷の神酒"]), (5, 14, 28))
        self.assertEqual(self.post("request_evo_item_stock", "8")["item_array"], [])

    def test_first_drop_can_strengthen_a_new_starter_and_preserve_discovery(self):
        args = dict(cam_mode=False, area_id=2001)
        self.post("request_battleSeq", "8", **args, help_user_id=0)
        self.post("request_useStamina", "8", **args, use_stamina=-1)
        cleared = self.post("request_battle_clr", "8", btlclr_json='{"area_id":2001}')
        unit, = cleared["chara_array"]
        self.assertEqual(unit["char_id"], 21)
        fusion = dict(char_id=1, serial_no=0, material=[dict(char_id=21, serial_no=unit["serial_no"])])
        result = self.post("request_synth", "8", synth_json=json.dumps(fusion))
        self.assertGreater(result["new_param"]["exp"], 0)
        stock, = self.post("request_stock", "8", session_id="resumed")["stock_array"]
        self.assertEqual((stock["char_id"], stock["exp"]), (1, result["new_param"]["exp"]))
        entries = self.post("request_dukan", "8")["chara_array"]
        unit = next(r for r in entries if r["param"]["em_id"] == 21)
        self.assertEqual((unit["got_flag"], unit["find_flag"]), (False, True))
