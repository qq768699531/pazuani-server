"""Signed MyPageResponse reflects the same activities as the individual panels."""

from tests import player_fixtures
from database import core
from database.activities import Activities
from game import character_inventory
from tests import fixtures, test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase


class ActivityHomeTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    def test_activity_entries_require_a_complete_tutorial_and_available_catalog(self):
        character_inventory.acquire_starter(self.db, "2", 0, 1, self.catalog)
        keys = ("insessionAwakeEvent", "sugoroku_id", "survival_id", "tough_enemy_id")
        page = self.post("request_mypage", "2")
        self.assertEqual([page[key] for key in (*keys, "quest_id")], [0] * 5)
        self.assertEqual(page["campaign"]["bigBoss"], 0)
        player_fixtures.mark_tutorial_complete(self.db, "2")
        page = self.post("request_mypage", "2")
        self.assertEqual([page[key] for key in keys], [1] * 4)
        self.assertEqual(page["campaign"]["bigBoss"], self.post("request_bigboss_top", "2")["num"])
        self.assertEqual((page["campaign"]["bigbossStartTime"], page["campaign"]["bigbossEndTime"]), (0, 0))
        self.catalog.pop(21)
        page = self.post("request_mypage", "2")
        self.assertEqual([page[key] for key in (*keys, "quest_id")], [0, 1, 0, 0, 0])
        self.catalog.pop(1381)
        page = self.post("request_mypage", "2")
        self.assertEqual([page[key] for key in (*keys, "quest_id")], [0] * 5)

    def test_friend_points_and_available_draw_tabs_are_not_stale(self):
        page = self.post("request_mypage")
        self.assertEqual(page["gachaPossible"], self.post("request_gacha_param2")["gachaPossible"])
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "friend", 321)
        fixtures.open_pool(self.db, "friend", [1])
        page = self.post("request_mypage")
        self.assertTrue(page["gachaPossible"])
        self.assertEqual(page["friend_p"], 321)
        self.assertEqual(page["friend_p"], self.post("request_gacha_param")["friend_p"])
