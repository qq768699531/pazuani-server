"""Signed sale receipts include the per-awakening anitama component."""

import json

from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase


class AwakenedSaleTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    def test_bulk_sale_pays_each_units_awakening_bonus_once(self):
        units = []
        for _ in range(4):
            args = dict(area_id=2001, cam_mode=False)
            self.post("request_battleSeq", **args, help_user_id=-1)
            self.post("request_useStamina", **args, use_stamina=-1)
            drop = self.post("request_battle_clr", btlclr_json=json.dumps(args))["chara_array"][0]
            units.append(dict(char_id=drop["char_id"], serial_no=drop["serial_no"]))
        recipe = dict(units[0], material=units[1:3])
        unit = self.post("request_awake_synth", synth_json=json.dumps(recipe))["new_param"]
        self.assertEqual(unit["awake_param"]["lv"], 2)
        self.assertEqual((unit["param"]["anitama"], unit["param"]["anitama_awake"]), (100, 100))
        rows = json.dumps([dict(chara_id=u["char_id"], serial_no=u["serial_no"])
                           for u in (units[0], units[3])])
        before = self.post("request_exchange_anitama", exchange_type=0)["m_user_anitama"]
        receipt = self.post("request_stock_sell", chara_list=rows)
        self.assertEqual(receipt["anitama"], 400)
        self.assertEqual(receipt["new_anitama"], before + 400)
        self.post("request_stock_sell", chara_list=rows, expected=400)
        self.assertEqual(self.post("request_exchange_anitama", exchange_type=0)["m_user_anitama"],
                         before + 400)
