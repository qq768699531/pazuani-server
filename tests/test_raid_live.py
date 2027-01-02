"""Signed raid lifecycle with production catalog and isolated accounts."""
from game.player import usable_item_count
from database.activities import Activities
import tempfile
from unittest.mock import patch

from tests import player_fixtures
from database import core
from game import character_definitions, character_inventory, missions, wallet
from tests.mysql_instance import test_db
from tests.test_simulated_routes import SignedRequestCase


class RaidTests(SignedRequestCase):
    def setUp(self):
        self.db = test_db(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = (b"local-cipher", b"local-signature", 63000)
        self.catalog = character_definitions.load(self.db)
        for index, user in enumerate(("1", "2")):
            character_inventory.acquire_starter(self.db, user, index, index*4+1, self.catalog)
            player_fixtures.mark_tutorial_complete(self.db, user)

    def target(self):
        self.open_raid()
        self.assertTrue(self.post("request_bigboss_top")["onSeason"])
        self.summon_raid()
        boss, = self.post("request_bigboss_list", page_no=1)["bossList"]
        return dict(uid=boss["uniqueID"], finder_id=boss["finderID"], lv=boss["lv"])

    def test_raid_result_accepts_its_own_mission_report_without_advancing_ordinary_goals(self):
        target = self.target()
        report = dict.fromkeys((key for key, _, _ in missions.GOALS), 5)
        report["defeat_enemy_array"] = []
        route = "request_mission_update_battle_param"
        for damage, outcome in ((100, 2), (516, 1)):
            ready = self.post("request_bigboss_ready", **target)
            choice, = self.post("request_battle_friend_list", big_boss=True)["drawList"]
            self.assertEqual(choice["param"]["friend_id"], -1)
            confirmation = dict(myId=int(ready["userID"]), tgtId=choice["param"]["friend_id"],
                                isFriend=not choice["wanderer"], point=choice["point"])
            self.post("request_bigboss_battleSeq", **target, use_bp=ready["bpRates"][0]["point"],
                      helper_id=confirmation["tgtId"])
            self.post("request_useBp")
            self.post("request_support_bonus", **confirmation, expected=400)
            self.post(route, **report, http=409)
            result = self.post("request_bigboss_result", damage=damage, medal_boost_rate=1)
            self.assertEqual(result["resultType"], outcome)
            self.assertIsNone(self.post(route, **report))
            self.post("request_mypage")
            self.assertEqual(self.post("request_support_bonus", **confirmation)["friend_p_add"], 0)
            self.assertEqual(self.post("request_bigboss_result", damage=damage, medal_boost_rate=1), result)
            self.post("request_support_bonus", **confirmation, expected=400)
            self.post(route, **report)
            self.post(route, **dict(report, max_chain_num=6), http=409)
            self.assertEqual(self.post("request_mission")["m_user_data"][0]["em_mission_line"], 0)
        self.assertEqual(self.post("request_bigboss_top")["point"], 60)

    def _finish_with_friend(self):
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        normal, = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        target = self.target()
        ready = self.post("request_bigboss_ready", **target)
        ally, = self.post("request_battle_friend_list", big_boss=True)["drawList"]
        self.assertEqual((ally["point"], ally["param"]["friend_id"]), (0, 2))
        args = dict(myId=int(ready["userID"]), tgtId=ally["param"]["friend_id"],
                    isFriend=not ally["wanderer"], point=ally["point"])
        self.post("request_bigboss_battleSeq", **target, use_bp=ready["bpRates"][0]["point"],
                  helper_id=args["tgtId"])
        self.post("request_useBp")
        self.post("request_bigboss_result", damage=516, medal_boost_rate=1.0)
        return normal, args

    def test_raid_zero_confirmation_after_lender_deletes_save(self):
        _, args = self._finish_with_friend()
        self.assertTrue(player_fixtures.delete_save(self.db, "2"))
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "friend", 37)
        self.post("request_mypage")
        for bad in (dict(point=1), dict(isFriend=False), dict(tgtId=3), dict(tgtId=-1)):
            self.post("request_support_bonus", **dict(args, **bad), expected=400)
        row = self.post("request_support_bonus", **args)
        self.assertEqual((row["friend_p_add"], row["friend_p_new"]), (0, 37))
        self.post("request_support_bonus", **args, expected=400)
        with core.transaction(self.db, Activities) as tx:
            self.assertFalse(tx.save_exists("2"))
            self.assertIsNone(tx.registered_account(2))
            self.assertEqual(tx.value("1", "help.2", -1), -1)

    def test_raid_zero_confirmation_after_lender_removes_friend(self):
        _, args = self._finish_with_friend()
        self.post("request_delete_friend", "2", tgt_id=1)
        self.assertEqual(self.post("request_support_bonus", **args)["friend_p_add"], 0)
        self.assertEqual(self.post("request_support_notice", "2")["getPoint"], 0)

    def test_raid_friend_confirmation_uses_boss_list_without_ordinary_points_or_cooldown(self):
        normal, args = self._finish_with_friend()
        self.post("request_support_bonus", **dict(args, point=normal["point"]), expected=400)
        self.assertEqual(self.post("request_support_bonus", **args)["friend_p_add"], 0)
        self.post("request_support_bonus", **args, expected=400)
        self.assertEqual(self.post("request_support_notice", "2")["getPoint"], 0)
        fresh, = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        self.assertEqual((fresh["point"], fresh["use_timer"]), (normal["point"], 0))

    def test_finder_pays_once_and_recovers_the_same_raid(self):
        target = self.target()
        top = self.post("request_bigboss_top")
        self.assertEqual((top["num"], top["remaining_num"]), (1, -1))
        self.assertTrue(top["noEntry"])
        ready = self.post("request_bigboss_ready", **target)
        self.assertEqual([item["point"] for item in ready["bpRates"]], [1, 2, 3])
        args = dict(target, use_bp=2, helper_id=-1)
        self.post("request_useBp", expected=2008)
        start = self.post("request_bigboss_battleSeq", **args)
        self.assertEqual(start, self.post("request_bigboss_battleSeq", **args))
        seq = start["seq"]
        self.assertEqual(seq["atk_rate"], 2.5)
        slot, = seq["battle_sequence"][0]["slot_array"]
        self.assertTrue(slot["boss"])
        self.assertNotEqual(slot["param"]["em_race"], 1)
        self.assertEqual(slot["param"]["model_id"], ready["bossParam"]["modelID"])
        key = dict(return_key=seq["return_key"])
        self.assertTrue(self.post("request_battle_return_check", **key)["bigboss"])
        self.post("request_useBp")
        self.post("request_useBp")
        before = wallet.balance(self.db, "1")["money"]
        args = dict(damage=slot["param"]["em_hpnow"]+1000, medal_boost_rate=1)
        result = self.post("request_bigboss_result", **args)
        self.assertEqual(result, self.post("request_bigboss_result", **args))
        self.assertEqual((result["now_bp"], result["resultType"]), (1, 1))
        self.assertEqual(result["damagePoint"], 125)
        with core.transaction(self.db, Activities) as tx:
            self.assertEqual(usable_item_count(tx, "1", 18), 135)
        self.assertEqual(wallet.balance(self.db, "1")["money"], before + result["ryo"])
        self.assertFalse(self.post("request_battle_return_check", **key)["bigboss"])
        top = self.post("request_bigboss_top")
        self.assertEqual((top["point"], top["next_point"], top["noEntry"]), (135, 15, False))
        hit, = self.post("request_bigboss_history", page_no=1, **target)["historys"]
        self.assertEqual((hit["attackNum"], hit["attackTotalValue"]), (1, 500))

    def test_assist_history_icon_matches_the_attackers_current_party_after_relogin(self):
        self.catalog[5]["costume_model_id"] = 9
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        target = self.target()
        self.post("request_bigboss_help", uid=target["uid"])
        self.give_costume_tickets("2")
        self.post("request_costume_change", "2", em_id=5, serial_no=0, costume_change_id=8)
        self.post("request_bigboss_battleSeq", "2", **target, use_bp=1, helper_id=-1)
        self.post("request_bigboss_result", "2", damage=250, medal_boost_rate=1)
        hit, = self.post("request_bigboss_history", session_id="resumed", page_no=1, **target)["historys"]
        leader = hit["equip_array"][0]
        self.assertEqual((hit["user_id"], leader["param"]["model_id"], leader["costume_change_id"]), (2, 4, 8))
        self.assertEqual(hit["leaderModelID"], leader["costume_change_id"])
        self.post("request_costume_change_cancel", "2", em_id=5, serial_no=0)
        refreshed, = self.post("request_bigboss_history", page_no=1, **target)["historys"]
        self.assertEqual((refreshed["leaderModelID"], refreshed["attackTotalValue"]), (4, 250))

    def test_shared_raid_is_private_until_help_and_cannot_be_farmed_after_expiry(self):
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        target = self.target()
        self.post("request_bigboss_ready", "2", **target, expected=2008)
        self.post("request_bigboss_help", uid=target["uid"])
        self.assertEqual(self.post("request_bigboss_list", "2", page_no=1)["bossNum"], 1)
        boss = self.post("request_bigboss_ready", "2", **target)["bossParam"]
        self.post("request_bigboss_battleSeq", "2", **target, use_bp=1, helper_id=1)
        before = wallet.balance(self.db, "2")["money"]
        with patch("game.server_clock.unix_seconds", return_value=boss["escapeTime"]):
            result = self.post("request_bigboss_result", "2", damage=500, medal_boost_rate=1)
            self.assertEqual((result["resultType"], result["damagePoint"], result["ryo"]), (3, 0, 0))
            report = dict.fromkeys((key for key, _, _ in missions.GOALS), 0)
            self.post("request_mission_update_battle_param", "2", **report, defeat_enemy_array=[])
            self.assertEqual(self.post("request_bigboss_result", "2", damage=500, medal_boost_rate=1), result)
            self.assertEqual(wallet.balance(self.db, "2")["money"], before)
