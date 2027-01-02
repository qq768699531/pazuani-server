"""6.3.0 MyPageRaidList and GameCockpit."""
import json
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

    def test_campaign_tickets_are_counted_once_per_enemy_and_can_summon(self):
        from database.commander import CommanderTransaction
        from game import commander_state
        from game.domain.experience import ExperienceCurve
        curve = ExperienceCurve(100, 20, 1)
        with core.transaction(self.db, CommanderTransaction) as tx:
            commander_state.edit_progress(tx, "1", dict(experience=str(curve.threshold(923)), stamina=100, bp=3),
                                          {"experience", "stamina", "bp"})
        stages = self.post("request_mypage_stage", cam_mode=True, adv_event_mode=False)["stage_array"]
        stage, = [r for r in stages if r["stage_name"] == "【妖魔符】を獲得せよ！"]
        rows = self.post("request_mypage_area", stage_id=stage["stage_id"], cam_mode=True)["area_array"]
        self.assertEqual([(r["area_consumption"], r["num_battle"]) for r in rows], [(30, 3), (20, 2), (10, 2)])
        total = 0
        for row, count, money, xp in zip(reversed(rows), (6, 11, 17), (750, 5850, 5200), (152, 618, 1388)):
            args = dict(area_id=row["area_id"], cam_mode=True)
            self.post("request_mypage_battle_start", **args)
            seq = self.post("request_battleSeq", help_user_id=-1, **args)
            self.assertEqual(sum(len(w["slot_array"]) for w in seq["battle_sequence"]), count)
            for wave in seq["battle_sequence"]:
                self.assertEqual([(d["slot"], d["type"]) for d in wave["drop_array"]],
                                 [(i, 54) for i in range(len(wave["slot_array"]))])
            self.assertEqual(self.listing()["itemNum"], total)
            self.post("request_useStamina", use_stamina=-1, **args)
            self.post("request_useStamina", use_stamina=-1, **args)
            result = self.post("request_battle_clr", btlclr_json=json.dumps(args))
            self.assertEqual((result["get_money"], result["get_exp"]), (money, xp))
            self.post("request_battle_clr", btlclr_json=json.dumps(args), expected=400)
            total += count
            self.assertEqual(self.listing()["itemNum"], total)
        self.post("request_use_item", item_id=10, num=1)
        self.assertEqual(self.listing()["itemNum"], 33)

    def test_recorded_raid_has_the_same_race_in_list_and_battle(self):
        template = self.catalog[100032]
        self.catalog[100032] = dict(template, resource_only=False, name="にゃんたくろーす", model_id=100032,
                                    param=dict(template["param"], em_id=100032, model_id=100032,
                                               em_name="にゃんたくろーす", em_attribute=2))
        # 6.30 GetSCharaFilePath / GetLCharaFilePath add one to the wire index.
        self.assertEqual(self.post("request_bigboss_top")["model_id"], 100031)
        self.summon_raid()
        boss, = self.listing()["bossList"]
        self.assertEqual((boss["raceName"], boss["modelID"]), ("神族", 100031))
        target = dict(uid=boss["uniqueID"], finder_id=boss["finderID"], lv=1)
        seq = self.post("request_bigboss_battleSeq", **target, use_bp=1, helper_id=-1)["seq"]
        slot, = seq["battle_sequence"][0]["slot_array"]
        self.assertEqual(slot["param"]["em_race"], 5)

    def test_raid_three_bp_attack_matches_confirmation(self):
        self.clear()
        self.post("request_use_item", item_id=10, num=1)
        boss, = self.listing()["bossList"]
        target = dict(uid=boss["uniqueID"], finder_id=boss["finderID"], lv=boss["lv"])
        ready = self.post("request_bigboss_ready", **target)
        self.assertEqual([r["atkRate"] for r in ready["bpRates"]], [1, 2.5, 5.5])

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
