"""v63000 awakening with a duplicate carrying an unfilled grace slot."""

import json

from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase


class AwakeningSlotTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    def recruit(self):
        args = dict(area_id=2001, cam_mode=False)
        self.post("request_battleSeq", **args, help_user_id=-1)
        self.post("request_useStamina", **args, use_stamina=-1)
        drop = self.post("request_battle_clr", btlclr_json=json.dumps(args))["chara_array"][0]
        return dict(char_id=drop["char_id"], serial_no=drop["serial_no"])

    def test_awakening_with_slotted_duplicate_opens_two_slots(self):
        target, material, extra = [self.recruit() for _ in range(3)]
        first = self.post("request_grace_synth", synth_json=json.dumps(dict(material, material=[extra])))
        self.assertEqual(first["new_param"]["grace_num"], 1)
        recipe = json.dumps(dict(target, material=[material]))
        unit = self.post("request_awake_synth", synth_json=recipe)["new_param"]
        self.assertEqual(unit["awake_param"]["lv"], 1)
        self.assertEqual(unit["grace_num"], 2)
        self.assertEqual([g["em_grace_id"] for g in unit["grace"]], [-1, -1])
        stock = self.post("request_stock")["stock_array"]
        remaining, = [row for row in stock if row["char_id"] == target["char_id"]]
        self.assertEqual((remaining["serial_no"], remaining["grace_num"]), (target["serial_no"], 2))
