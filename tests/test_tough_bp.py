"""Battle point recovery on signed strong-enemy confirmations."""

from unittest.mock import patch

from game import server_clock
from tests import test_challenge_live
from tests.test_simulated_routes import SignedRequestCase


class ToughEnemyRecovery(SignedRequestCase):
    setUp = test_challenge_live.ChallengeTests.setUp

    def test_new_selection_replaces_only_an_unpaid_sequence(self):
        top = self.post("request_tough_enemy")
        event = top["tough_enemy_id"]

        def select(index, option):
            row = top["tough_enemy_data"][index]
            area, difficulty = row["em_area_id"], row["em_difficulty"]
            ready = self.post("request_tough_enemy_ready", tough_enemy_id=event,
                              area_id=area, difficulty=difficulty)
            return dict(area_id=area, help_user_id=-1, cam_mode=True, em_tough_enemy_id=event,
                        em_difficulty=difficulty, attack_rate=ready["m_bpRates"][option]["m_atkRate"])

        def start(selection):
            return self.post("request_tough_enemy_event_start", **selection)["m_battle_sequence"]["return_key"]

        first = select(0, 0)
        initial = start(first)
        self.assertEqual(start(first), initial)
        changed = start(select(1, 0))
        self.assertFalse(self.post("request_battle_return_check", return_key=initial)["battle"])
        second = select(1, 1)
        current = start(second)
        self.assertFalse(self.post("request_battle_return_check", return_key=changed)["battle"])
        self.post("request_tough_enemy_useBp", useBp=1, expected=2500)
        self.assertEqual(self.post("request_mypage")["user_status"]["bp"], 3)
        self.post("request_tough_enemy_useBp", useBp=2)
        self.post("request_tough_enemy_event_start", **first, expected=2500)
        self.assertEqual(start(second), current)
        self.assertTrue(self.post("request_battle_return_check", return_key=current)["battle"])
        self.post("request_tough_enemy_useBp", useBp=2)
        self.assertEqual(self.post("request_mypage")["user_status"]["bp"], 1)
        self.post("request_tough_enemy_user_update", tough_enemy_id=event, difficulty=second["em_difficulty"],
                  damage=100, medal_log10=0, medal_boost_rate=1.0)
        self.assertFalse(self.post("request_battle_return_check", return_key=current)["battle"])
        for difficulty, hp in ((0, 10_000), (1, 99_999_900)):
            ready = self.post("request_tough_enemy_ready", tough_enemy_id=event, difficulty=difficulty,
                              area_id=top["tough_enemy_data"][difficulty]["em_area_id"])
            self.assertEqual(ready["m_toughEnemyInfo"]["m_hp"], hp)

    def test_confirmation_and_retries_report_time_to_full_without_charging_again(self):
        now = server_clock.unix_seconds()
        with patch("game.server_clock.unix_seconds", return_value=now):
            top = self.post("request_tough_enemy")
            row = top["tough_enemy_data"][0]
            ready = self.post("request_tough_enemy_ready", tough_enemy_id=top["tough_enemy_id"],
                              area_id=row["em_area_id"], difficulty=row["em_difficulty"])
            rate = ready["m_bpRates"][1]
            self.assertEqual(rate["m_point"], 2)
            self.post("request_tough_enemy_event_start", area_id=row["em_area_id"], help_user_id=-1,
                      cam_mode=True, attack_rate=rate["m_atkRate"], em_tough_enemy_id=top["tough_enemy_id"],
                      em_difficulty=row["em_difficulty"])
            self.post("request_tough_enemy_useBp", useBp=1, expected=2500)
            self.assertEqual(self.post("request_mypage")["user_status"]["bp"], 3)
            self.assertEqual(self.post("request_tough_enemy_useBp", useBp=2), {"m_bp_rec_all": 7200})
        for elapsed, remaining, bp in ((60, 7140, 1), (3600, 3600, 2), (7200, 0, 3)):
            with patch("game.server_clock.unix_seconds", return_value=now + elapsed):
                self.assertEqual(self.post("request_tough_enemy_useBp", useBp=2), {"m_bp_rec_all": remaining})
                self.assertEqual(self.post("request_mypage")["user_status"]["bp"], bp)
