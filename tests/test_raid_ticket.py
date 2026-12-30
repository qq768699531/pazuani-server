"""6.3.0 MyPageRaidList and GameCockpit."""
from database.activities import Activities
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from client.network_response import NETWORK_RESPONSE_ID
from database import core
from game import gifts, raids
from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase


class RaidTicketTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    def listing(self):
        return self.post("request_bigboss_list", page_no=1)

    def clear(self):
        args = dict(area_id=2001, cam_mode=False)
        self.post("request_mypage_battle_start", **args)
        seq = self.post("request_battleSeq", help_user_id=-1, **args)
        self.assertEqual(self.listing()["itemNum"], 0)
        self.post("request_useStamina", use_stamina=-1, **args)
        result = dict(btlclr_json='{"area_id":2001}', b_survival=0, b_sugoroku=0,
                      sugoroku_id=0, puzzle_mission_clear_num=0, medal_boost_rate=1)
        first = self.post("request_battle_clr", **result)
        self.assertEqual(self.post("request_battle_clr", **result), first)
        return seq

    def test_ordinary_clear_then_summon_and_expire(self):
        self.assertEqual(self.post("request_bigboss_top")["num"], 0)
        self.assertEqual(self.listing(), dict(bossList=[None], pageNo=1, pageNum=1, itemNum=0, bossNum=0))
        self.post("request_use_item", item_id=10, num=1,
                  expected=NETWORK_RESPONSE_ID.RETCODE_USEITEM_DONT_HAVE)
        waves = self.clear()["battle_sequence"]
        self.assertEqual([(i, d["slot"]) for i, wave in enumerate(waves)
                          for d in wave["drop_array"] if d["type"] == 54], [(len(waves)-1, 0)])
        item, = [i for i in self.post("request_user_item")["user_items"] if i["item_id"] == 10]
        self.assertEqual((item["num"], item["param"]["icon_id"]), (1, 54))
        self.assertEqual(self.listing()["itemNum"], 1)
        self.post("request_use_item", item_id=10, num=1)
        boss, = self.listing()["bossList"]
        self.assertEqual(self.listing()["itemNum"], 0)
        self.assertEqual(self.post("request_mypage")["campaign"]["bigBoss"], 1)
        with patch("game.server_clock.unix_seconds", return_value=boss["escapeTime"]):
            self.assertEqual(self.listing()["bossList"], [None])
            self.assertEqual(self.post("request_bigboss_top")["num"], 0)

    def test_closed_event_rejects_ticket_without_spending_it(self):
        self.clear()
        with patch.object(raids, "available", return_value=False):
            self.post("request_use_item", item_id=10, num=1,
                      expected=NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_SEASON_END)
        self.assertEqual(self.listing()["itemNum"], 1)
        self.assertEqual(self.listing()["bossList"], [None])

    def test_concurrent_use_does_not_replace_an_active_boss_or_debit_twice(self):
        self.clear()
        with core.transaction(self.db, Activities) as tx:
            gifts.grant_item(tx, "1", 10, 1)

        def summon(_):
            self.post("request_use_item", item_id=10, num=1, expected=0)

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(summon, range(2)))
        view = self.listing()
        self.assertEqual((view["bossNum"], view["itemNum"], view["bossList"][0]["lv"]), (1, 1, 1))
