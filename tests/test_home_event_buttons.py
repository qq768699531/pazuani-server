"""Check the 6.3.0 home button against the signed challenge routes."""

from unittest.mock import patch

from tests import player_fixtures
from database import core
from database.activities import Activities
from game import character_inventory, server_clock
from tests import test_challenge_live
from tests.test_simulated_routes import SignedRequestCase


class HomeEventButtons(SignedRequestCase):
    setUp = test_challenge_live.ChallengeTests.setUp

    def buttons(self, user="1"):
        return self.post("request_home_param", user, vc="63000")["btn"]

    def test_tough_enemy_shows_the_current_survival_deadline_on_each_home_visit(self):
        end = server_clock.week_end()
        with patch("game.server_clock.unix_seconds") as clock:
            for now in (end - 1, end):
                clock.return_value = now
                banner = self.post("request_mypage_stage", cam_mode=True, adv_event_mode=False)["survival_info"]
                self.assertEqual(self.buttons(), [dict(iNo=i, szLable=banner["end_date"]) for i in (5, 3)])
                self.assertEqual(self.post("request_mypage")["tough_enemy_id"],
                                 self.post("request_tough_enemy")["tough_enemy_id"])

    def test_tutorial_and_unavailable_challenge_hide_tough_enemy(self):
        character_inventory.acquire_starter(self.db, "2", 0, 1, self.catalog)
        self.assertEqual(self.buttons("2"), [])
        player_fixtures.mark_tutorial_complete(self.db, "2")
        self.assertEqual([button["iNo"] for button in self.buttons("2")], [5, 3])
        self.catalog.pop(100138)
        self.assertEqual([b["iNo"] for b in self.buttons("2")], [3])
        self.catalog.pop(21)
        self.assertEqual(self.buttons("2"), [])

    def test_special_awake_uses_the_same_button_as_normal_after_claim(self):
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "awake.claimed.21", 1)
        self.catalog.pop(21)
        self.assertEqual(self.post("request_mypage")["insessionAwakeEvent"], 2)
        self.assertIn(3, [b["iNo"] for b in self.buttons()])
        self.catalog.pop(25)
        self.assertNotIn(3, [b["iNo"] for b in self.buttons()])
