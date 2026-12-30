"""A delayed selection must still refer to the boss visible to the friend."""

from unittest.mock import patch

from client.network_response import NETWORK_RESPONSE_ID
from tests import test_raid_live
from tests.test_simulated_routes import SignedRequestCase


class RaidLateSelection(SignedRequestCase):
    setUp = test_raid_live.RaidTests.setUp

    def select_shared(self):
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        self.post("request_bigboss_top")
        self.summon_raid()
        own, = self.post("request_bigboss_list", page_no=1)["bossList"]
        self.post("request_bigboss_help", uid=own["uniqueID"])
        self.post("request_bigboss_top", "2")
        rows = self.post("request_bigboss_list", "2", page_no=1)["bossList"]
        shared, = (row for row in rows if row and row["uniqueID"] == own["uniqueID"])
        return shared, dict(uid=shared["uniqueID"], finder_id=shared["finderID"], lv=shared["lv"])

    def test_delayed_help_for_escape_does_not_share_replacement(self):
        self.summon_raid()
        own, = self.post("request_bigboss_list", page_no=1)["bossList"]
        with patch("game.server_clock.unix_seconds", return_value=own["escapeTime"]):
            self.summon_raid()
            replacement, = self.post("request_bigboss_list", page_no=1)["bossList"]
            self.post("request_bigboss_help", uid=own["uniqueID"],
                      expected=NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_ESCAPE)
            self.assertTrue(replacement["helpUsable"])
            self.assertEqual(self.post("request_bigboss_list", page_no=1)["bossList"], [replacement])

    def test_friend_ready_keeps_escape_code_after_finder_refreshes(self):
        # MyPageRaidConfirmation.connectError distinguishes DEAD (2008) from ESCAPE (2009).
        shared, selection = self.select_shared()
        with patch("game.server_clock.unix_seconds", return_value=shared["escapeTime"]):
            self.post("request_bigboss_ready", "2", **selection, expected=2009)
            self.post("request_bigboss_top")
            self.post("request_bigboss_ready", "2", **selection, expected=2009)

    def test_defeated_boss_does_not_become_an_escape_after_its_deadline(self):
        shared, selection = self.select_shared()
        ready = self.post("request_bigboss_ready", **selection)
        helper, = self.post("request_battle_friend_list", big_boss=True)["drawList"]
        sequence = self.post("request_bigboss_battleSeq", **selection, use_bp=ready["bpRates"][0]["point"],
                             helper_id=helper["param"]["friend_id"])["seq"]
        self.post("request_useBp")
        self.post("request_bigboss_result", damage=shared["hp"], medal_boost_rate=sequence["medal_boost_rate"])
        self.post("request_bigboss_top")
        with patch("game.server_clock.unix_seconds", return_value=shared["escapeTime"]):
            self.post("request_bigboss_ready", "2", **selection, expected=2008)
            self.post("request_bigboss_help", uid=shared["uniqueID"],
                      expected=NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)

    def test_friend_battle_start_arriving_after_escape_does_not_spend_bp(self):
        shared, selection = self.select_shared()
        ready = self.post("request_bigboss_ready", "2", **selection)
        helper, = self.post("request_battle_friend_list", "2", big_boss=True)["drawList"]
        with patch("game.server_clock.unix_seconds", return_value=shared["escapeTime"]):
            before = self.post("request_mypage", "2")["user_status"]["bp"]
            self.summon_raid()
            replacement, = self.post("request_bigboss_list", page_no=1)["bossList"]
            self.assertNotEqual(replacement["uniqueID"], shared["uniqueID"])
            self.post("request_bigboss_battleSeq", "2", **selection, use_bp=ready["bpRates"][0]["point"],
                      helper_id=helper["param"]["friend_id"], expected=2009)
            self.assertEqual(self.post("request_mypage", "2")["user_status"]["bp"], before)
            self.assertEqual(self.post("request_bigboss_list", page_no=1)["bossList"], [replacement])
