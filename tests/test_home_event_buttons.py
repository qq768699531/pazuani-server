"""Check the 6.3.0 home button against the signed challenge routes."""

from unittest.mock import patch

import database.player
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
                self.assertEqual(self.buttons(), [dict(iNo=5, szLable=banner["end_date"])])
                self.assertEqual(self.post("request_mypage")["tough_enemy_id"],
                                 self.post("request_tough_enemy")["tough_enemy_id"])

    def test_tutorial_and_unavailable_challenge_hide_tough_enemy(self):
        character_inventory.acquire_starter(self.db, "2", 0, 1, self.catalog)
        self.assertEqual(self.buttons("2"), [])
        database.player.mark_tutorial_complete(self.db, "2")
        self.assertEqual([button["iNo"] for button in self.buttons("2")], [5])
        self.catalog.pop(156)
        self.assertEqual(self.buttons("2"), [])
