import json
from unittest import TestCase
from unittest.mock import patch

from game import weekday_battles
from tools import mysql_definitions
from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase
from database import core
from database.activities import Activities
from game import character_inventory, wallet


class OrdinaryMaterials(TestCase):
    def test_all_five_trees_have_distinct_icons_and_drop_sources(self):
        materials = {name: (key, icon) for key, _, icon, *_rest, name, _ in mysql_definitions.initial_rows()}
        found = set()
        for day, attribute in enumerate("魔炎氷嵐聖"):
            with patch("game.server_clock.unix_seconds", return_value=1893974400 + day * 86400):
                rows = weekday_battles.rows(640 + day)
            drops = {d["material_id"] for r in rows.values() for d in r["drops"] if "material_id" in d}
            self.assertEqual(len(drops), 8)
            self.assertIn(materials[attribute + "の木"][0], drops)
            found.update(drops)
        self.assertEqual({icon for key, icon in materials.values() if key in found}, set(range(5, 45)))

    def test_recipes_preserve_source_counts_and_special_requirements(self):
        data = mysql_definitions.seed_data()
        recipes = {}
        for book, model, slot, key, name in data["evolution_recipes"]["rows"]:
            recipes.setdefault((book, model), []).append(name)
        self.assertEqual(recipes[22, 22], ["炎の枝", "炎の木"])
        self.assertEqual(recipes[85, 85], ["氷の木", "氷の木"])
        self.assertEqual(recipes[34, 34], ["聖の枝", "聖の木"])
        self.assertEqual(recipes[2, 2], ["炎の般若仮面", "炎の般若仮面", "炎の家紋"])
        self.assertNotIn((144, 164), recipes)
        self.assertNotIn((547, 591), recipes)
        self.assertIn([5028, 7687, "を組の頭・町田辰五郎", 6, 5029, 7688, "禁裏御守衛総督・町田辰五郎", 7],
                      data["evolution_routes"]["rows"])
        self.assertEqual(recipes[5028, 7687], ["青の龍玉", "青の龍玉", "白の龍玉", "黒の龍玉", "虹の龍玉"])


class TreeEvolution(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    @patch("game.server_clock.unix_seconds", return_value=1894060800)
    def test_tree_drop_inventory_and_one_time_consumption(self, clock):
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", money=1000)
            base = character_inventory.GrantBatch(tx, "1", self.catalog).grant(
                22, level=self.catalog[22]["param"]["em_maxlv"])
        args = dict(cam_mode=True, area_id=64101)
        with patch("game.battle_drops.secrets.randbelow", return_value=0):
            self.post("request_battleSeq", help_user_id=-1, **args)
        self.post("request_useStamina", use_stamina=-1, **args)
        self.post("request_battle_clr", btlclr_json=json.dumps(args))
        preview = self.post("request_evo_chara_id", em_id=22, awake_lv=0)
        self.assertEqual([(i["item_id"], i["icon_id"], i["num"]) for i in preview["material_array"]],
                         [(1002, 6, 1), (1009, 7, 1)])
        request = dict(src_id=22, src_sn=base["serial_no"], dst_id=23,
                       material_array=json.dumps([dict(item_type=2, item_id=i, item_sn=-1) for i in (1002, 1009)]))
        self.post("request_evo_compo", **request)
        self.post("request_evo_compo", **request, expected=400)
        held = self.post("request_evo_item_stock")["item_array"]
        self.assertEqual({r["evo_item_id"] for r in held if r["evo_item_num"]}, {1001, 1003})
