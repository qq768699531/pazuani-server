"""Signed raid requests from a finder and an assisting friend."""

from unittest.mock import patch

import database.player
from tests.test_simulated_routes import SignedRequestCase


class CooperativeRaid(SignedRequestCase):
    def setUp(self):
        super().setUp()
        self.placeholder_defaults = False
        for user in ("1", "2"):
            database.player.mark_tutorial_complete(self.db, user)
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        self.boss, = self.post("request_bigboss_list", page_no=1)["bossList"]
        self.target = dict(uid=self.boss["uniqueID"], finder_id=self.boss["finderID"], lv=self.boss["lv"])
        self.post("request_bigboss_help", uid=self.target["uid"])

    def start(self, user):
        return self.post("request_bigboss_battleSeq", user, **self.target, use_bp=1, helper_id=-1)

    def test_result_refreshes_the_whole_raid_badge(self):
        self.start("2")
        result = self.post("request_bigboss_result", "2", damage=100, medal_boost_rate=1)
        self.assertEqual(result["activeBoss"], 2)
        self.assertEqual(self.post("request_mypage", "2")["campaign"]["bigBoss"], 2)
        self.start("2")
        result = self.post("request_bigboss_result", "2", damage=400, medal_boost_rate=1)
        self.assertEqual(result["activeBoss"], 1)
        self.assertEqual(self.post("request_bigboss_list", "2", page_no=1)["bossNum"], 1)

    def test_finder_refresh_during_combat_does_not_move_the_assist_to_a_new_target(self):
        self.start("2")
        self.start("1")
        self.post("request_bigboss_result", damage=500, medal_boost_rate=1)
        fresh, = self.post("request_bigboss_list", page_no=1)["bossList"]
        self.assertNotEqual(fresh["uniqueID"], self.target["uid"])
        result = self.post("request_bigboss_result", "2", damage=500, medal_boost_rate=1)
        self.assertEqual(result["bossParam"]["uniqueID"], self.target["uid"])
        self.assertEqual((result["resultType"], result["bossParam"]["hp"]), (1, 0))
        self.assertEqual((result["ryo"], result["exp"], result["damagePoint"], result["findPoint"]),
                         (0, 0, 0, 0))
        self.assertEqual(self.post("request_bigboss_result", "2", damage=500, medal_boost_rate=1), result)
        live, = self.post("request_bigboss_list", page_no=1)["bossList"]
        self.assertEqual((live["uniqueID"], live["hp"]), (fresh["uniqueID"], fresh["hp"]))
        hit, = self.post("request_bigboss_history", "2", **self.target, page_no=1)["historys"]
        self.assertEqual((hit["user_id"], hit["attackTotalValue"]), (1, 500))

    def test_expired_target_reports_escape_after_finder_refresh(self):
        self.start("2")
        with patch("game.server_clock.unix_seconds", return_value=self.boss["escapeTime"]):
            self.post("request_bigboss_top")
            result = self.post("request_bigboss_result", "2", damage=500, medal_boost_rate=1)
        self.assertEqual(result["bossParam"]["uniqueID"], self.target["uid"])
        self.assertTrue(result["bossParam"]["escaped"])
        self.assertEqual((result["resultType"], result["ryo"], result["exp"], result["damagePoint"]),
                         (3, 0, 0, 0))
