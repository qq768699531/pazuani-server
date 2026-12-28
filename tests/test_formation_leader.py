"""Signed formation changes keep the leader in slot zero."""

from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase


class FormationLeaderTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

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
