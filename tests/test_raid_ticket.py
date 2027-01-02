"""6.3.0 MyPageRaidList and GameCockpit."""
import json
from database.activities import Activities
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from client.network_response import NETWORK_RESPONSE_ID
from database import core
from game import gifts, raid_season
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
        self.open_raid()
        self.post("request_use_item", item_id=10, num=1)
        self.assertEqual(self.listing()["itemNum"], 33)

    def test_recorded_raid_has_the_same_race_in_list_and_battle(self):
        self.open_raid(100032)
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
        self.open_raid()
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
        self.open_raid()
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
        top = self.post("request_bigboss_top")
        self.assertFalse(top["onSeason"])
        self.assertEqual((top["next_txt"], top["reward_name"], top["next_point"]), ("", "", 0))
        self.post("request_use_item", item_id=10, num=1,
                  expected=NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_SEASON_END)
        self.assertEqual(self.listing()["itemNum"], 1)
        self.assertEqual(self.listing()["bossList"], [None])
        with core.read(self.db, Activities) as tx:
            for key in ("enemy.raid", "raid", "raid_run"):
                self.assertIsNone(tx.snapshot("1", key))

    def test_unscheduled_existing_fight_keeps_its_ledger_and_pending_rewards(self):
        self.summon_raid()
        boss, = self.listing()["bossList"]
        target = dict(uid=boss["uniqueID"], finder_id=boss["finderID"], lv=1)
        self.post("request_bigboss_battleSeq", **target, use_bp=1, helper_id=-1)
        with core.transaction(self.db, Activities) as tx:
            raid = tx.snapshot("1", "raid")
            del raid["season"]
            tx.store("1", "raid", raid)
            tx.put("1", f'raid_points.{raid["boss"]["currentTime"] // 604800}', 60)
        with patch.object(raid_season, "DISCOVERY", None):
            self.assertEqual(self.post("request_bigboss_top")["point"], 60)
            first = self.post("request_bigboss_result", damage=500)
            self.assertEqual(first["beforeTotalPoint"], 60)
            self.assertEqual(first, self.post("request_bigboss_result", damage=500))
            self.assertEqual(self.post("request_bigboss_top")["point"], 120)
            self.assertEqual(self.post("request_mail_all_open")["money"], 600)
            self.assertEqual(self.post("request_mail_all_open")["money"], 0)

    def test_discovery_ends_without_canceling_the_fight_or_rolling_over_its_points(self):
        self.clear()
        end = 3000 * 604800
        with patch.object(raid_season, "DISCOVERY", raid_season.Discovery(end - 100, end, (73,))), \
                patch("game.server_clock.unix_seconds") as clock:
            clock.return_value = end - 101
            self.assertFalse(self.post("request_bigboss_top")["onSeason"])
            clock.return_value = end - 100
            self.assertTrue(self.post("request_bigboss_top")["onSeason"])
            campaign = self.post("request_mypage")["campaign"]
            self.assertEqual((campaign["bigbossStartTime"], campaign["bigbossEndTime"]), (end - 100, end))
            self.post("request_use_item", item_id=10, num=1)
            boss, = self.listing()["bossList"]
            target = dict(uid=boss["uniqueID"], finder_id=boss["finderID"], lv=1)
            clock.return_value = end
            self.assertFalse(self.post("request_bigboss_top")["onSeason"])
            campaign = self.post("request_mypage")["campaign"]
            self.assertEqual((campaign["bigBoss"], campaign["bigbossEndTime"]), (1, 0))
            self.post("request_use_item", item_id=10, num=1, expected=2010)
            self.post("request_bigboss_ready", **target)
            self.post("request_bigboss_battleSeq", **target, use_bp=1, helper_id=-1)
            self.post("request_useBp")
            first = self.post("request_bigboss_result", damage=500)
            self.assertEqual(first, self.post("request_bigboss_result", damage=500))
            self.assertEqual(self.post("request_bigboss_top")["point"], 60)
            self.assertEqual(self.post("request_mail_all_open")["money"], 600)
            self.assertEqual(self.post("request_mail_all_open")["money"], 0)
            with core.read(self.db, Activities) as tx:
                self.assertEqual(tx.value("1", f"raid_points.{end - 100}"), 60)
                self.assertEqual(tx.value("1", "raid_points.3000"), 0)

    def test_concurrent_use_does_not_replace_an_active_boss_or_debit_twice(self):
        self.open_raid()
        self.clear()
        with core.transaction(self.db, Activities) as tx:
            gifts.grant_item(tx, "1", 10, 1)

        def summon(_):
            self.post("request_use_item", item_id=10, num=1, expected=0)

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(summon, range(2)))
        view = self.listing()
        self.assertEqual((view["bossNum"], view["itemNum"], view["bossList"][0]["lv"]), (1, 1, 1))
