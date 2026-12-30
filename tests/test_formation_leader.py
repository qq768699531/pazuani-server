"""Signed formation changes keep the leader in slot zero."""

from database import core
from database.character import CharacterInventoryTransaction
from game import character_inventory
from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase


class FormationLeaderTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    def test_unawakened_stock_has_no_hidden_bonus_outside_the_restaurant(self):
        with core.transaction(self.db, CharacterInventoryTransaction) as tx:
            character_inventory.GrantBatch(tx, "1", self.catalog).grant(89)
        stock = self.post("request_mypage_chara")["stockCharaList"]
        self.post("request_equip_data")
        self.post("request_evo_item_stock")
        self.assertCountEqual([unit["char_id"] for unit in stock], [1, 89])
        for unit in stock:
            with self.subTest(char_id=unit["char_id"]):
                setting = self.post("request_user_stock_chara_setting_get",
                                    em_id=unit["char_id"], serial_no=unit["serial_no"])
                self.assertEqual(setting["is_restaurant"], unit["char_id"] == 1)
                self.assertEqual(setting["manpuku_rate"], 0.0)
                awake = unit["awake_param"]
                self.assertEqual((awake["lv"], awake["hp_up"], awake["atk_up"], awake["rec_up"]),
                                 (0, 0, 0, 0))

    def test_reject_leaderless_preset_without_changing_the_restaurant_or_active_party(self):
        self.post("request_equip", equip_tbl_id=1, tbl_id1_id0=1, tbl_id1_sn0=0)
        before = self.post("request_equip_data")
        leader = dict(em_id=1, serial_no=0)
        for selected in (1, 0):
            with self.subTest(selected=selected):
                self.post("request_equip", equip_tbl_id=selected, tbl_id0_id0=-1, tbl_id0_sn0=0,
                          tbl_id0_id1=1, tbl_id0_sn1=0, http=409)
                self.assertEqual(self.post("request_equip_data"), before)
                self.assertTrue(self.post("request_user_stock_chara_setting_get", **leader)["is_restaurant"])
