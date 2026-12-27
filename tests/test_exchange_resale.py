"""A new account cannot mint soul orbs by exchanging and selling recruits."""

import json
from unittest.mock import patch

import database.player
from game import gacha, server_clock
from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase


class ExchangeResaleTests(SignedRequestCase):
    def setUp(self):
        test_campaign_protocol.CampaignProtocolTests.setUp(self)
        database.player.initialize_saves(self.db)
        gacha.initialize(self.db)
        gacha.seed_guide_pools(self.db, self.catalog, startup=True)

    def sell(self, units):
        rows = [dict(chara_id=u["char_id"], serial_no=u["serial_no"]) for u in units]
        return self.post("request_stock_sell", chara_list=json.dumps(rows))

    def earn(self):
        args = dict(area_id=2001, cam_mode=False)
        self.post("request_battleSeq", help_user_id=-1, **args)
        self.post("request_useStamina", use_stamina=-1, **args)
        return self.sell(self.post("request_battle_clr", btlclr_json=json.dumps(args))["chara_array"])

    def exchange(self, page, key):
        menu = self.post("request_exchange_anitama", exchange_type=page)
        offer, = (r for r in menu["m_exchange_list"] if r["em_item_id"] == key)
        before = menu["m_user_anitama"]
        now = server_clock.unix_seconds()
        for day in range(1, 13):
            if before >= offer["em_price"]:
                break
            with patch("game.server_clock.unix_seconds", return_value=now + day * 86400):
                before = self.earn()["new_anitama"]
        receipt = self.post("request_exchange_anitama_execute", em_id=offer["em_id"])
        self.assertEqual(receipt, dict(anitama=offer["em_price"], new_anitama=before - offer["em_price"]))
        return before

    def test_exchange_water_walker_and_sell_for_less_than_the_purchase_price(self):
        before = self.exchange(0, 7628)
        unit, = (u for u in self.post("request_stock")["stock_array"] if u["char_id"] == 7628)
        self.assertEqual(unit["param"]["book_no"], 4836)
        after = self.sell([unit])
        self.assertLess(after["new_anitama"], before)

    def test_exchange_ten_draw_ticket_and_sell_all_ten(self):
        before = self.exchange(2, 4)
        result = self.post("request_friend_gacha", gacha_id=5, use_item=1, num=1, app_time=-1)
        self.assertEqual(len(result["chara_array"]), 10)
        after = self.sell(result["chara_array"])
        self.assertLess(after["new_anitama"], before)
