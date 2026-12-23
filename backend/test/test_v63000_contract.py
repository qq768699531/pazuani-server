"""Published v63000 requests. Client evidence in docs/V63000_TDD.md."""

import json
from unittest import mock

from game import character_definitions
from game import character_inventory
from game import commander_state
import database.admin_player
import database.commander
from game import numeric_rules
from game import recovery
from backend.test import fixtures, test_simulated_routes


class ClientContractTests(test_simulated_routes.SignedRequestCase):
    def test_stamina_overflow_survives_login(self):
        # Isolated save with one full bar in reserve, as reported in B06.
        with database.commander.commander_transaction(self.db) as tx:
            tx.save("1", 40, 100, 6, 100, (20, 180, 3, 3600))
        with mock.patch("game.server_clock.unix_seconds", return_value=4000):
            page = self.post("request_mypage")
            self.assertEqual(page["lv_status"]["pl_maxconsumption"], 20)
            self.assertEqual(page["user_status"]["stamina"], 40)
            session = self.post("request_token_credential", verifier="")["session_id"]
            again = self.post("request_mypage", session_id=session)["user_status"]
            self.assertEqual((again["stamina"], again["bp"], again["stm_need_sec"]), (40, 6, 180))

    def test_stamina_above_two_bars_still_rejects_the_save(self):
        with database.commander.commander_transaction(self.db) as tx:
            tx.save("1", 41, 100, 3, 100, (20, 180, 3, 3600))
        self.post("request_mypage", http=409)
        self.assertEqual(self.post("request_mypage", "2")["user_status"]["stamina"], 20)
        self.post("request_mypage", http=409)

    def test_level_up_banks_one_stamina_bar(self):
        progression = numeric_rules.load_commander_progression(self.db)
        rules = numeric_rules.load_recovery_rules(self.db)
        # The level cap rises at 4 and 7. Neither transition grants stamina.
        steps = ((100, 2, 40, 20), (121, 3, 40, 20), (144, 4, 40, 25),
                 (169, 5, 50, 25), (196, 6, 50, 25), (225, 7, 50, 30))
        with mock.patch("game.server_clock.unix_seconds", return_value=2000000000):
            for xp, level, balance, cap in steps:
                with self.subTest(level=level):
                    with database.commander.commander_transaction(self.db) as tx:
                        commander_state.award_in_transaction(tx, "1", xp, progression, rules)
                    page = self.post("request_mypage")
                    status = page["user_status"]
                    self.assertEqual((status["lv"], status["stamina"], status["bp"],
                                      page["lv_status"]["pl_maxconsumption"]), (level, balance, 6, cap))

    def test_cap_change_preserves_banked_stamina(self):
        progression = numeric_rules.load_commander_progression(self.db)
        rules = numeric_rules.load_recovery_rules(self.db)
        with database.commander.commander_transaction(self.db) as tx:
            tx.save("1", 40, 100, 3, 100, (20, 180, 3, 3600))
            commander_state.award_in_transaction(tx, "1", 365, progression, rules, now=4000)
        with mock.patch("game.server_clock.unix_seconds", return_value=4500):
            page = self.post("request_mypage")
            self.assertEqual(page["lv_status"]["pl_maxconsumption"], 25)
            self.assertEqual(page["user_status"]["stamina"], 40)

    def test_spent_overflow_starts_a_fresh_recovery_interval(self):
        with mock.patch("game.server_clock.unix_seconds", return_value=2000000000) as clock:
            progress = database.admin_player.player_state(self.db, "1")["progress"]
            database.admin_player.update_section(
                self.db, "1", "progress", {"stamina": 21}, progress["revision"])
            self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 21)
            rules = commander_state.recovery_rules(1, numeric_rules.load_recovery_rules(self.db))
            clock.return_value += 600
            recovery.update(self.db, "1", rules, resource="stamina", amount=2)
            clock.return_value += 179
            status = self.post("request_mypage")["user_status"]
            self.assertEqual((status["stamina"], status["stm_need_sec"]), (19, 1))
            clock.return_value += 1
            self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 20)

    def test_money_refresh_reads_both_cockpit_values(self):
        fixtures.update_wallet(self.db, "1", 17, 4)
        fixtures.update_wallet(self.db, "2", 9, 23)
        for user, expected in (("1", (17, 4)), ("2", (9, 23)), ("1", (17, 4))):
            data = self.post("request_update_money", user)
            self.assertEqual((data["money"], data["anitama"]), expected)
            self.assertIs(type(data["money"]), int)
            self.assertIs(type(data["anitama"]), int)

    def test_picture_option_is_read_back_when_options_reopen(self):
        other = self.post("request_option_get", "2", get_user_id=-1)
        for flag in (1, 2):
            self.post("request_option_set", awake_picture=flag)
            self.assertEqual(self.post("request_option_get", get_user_id=-1)["awake_picture"], flag)
            self.assertEqual(self.post("request_option_get", "2", get_user_id=-1), other)

    def test_remote_get_preserves_the_three_notification_switches(self):
        other = self.post("request_remote_get", "2", get_user_id=-1)
        for busho, friend, help_flag in ((1, 1, 1), (2, 1, 1)):
            sent = dict(rem_gacha=busho, rem_gacha_10=busho, rem_gacha_boss=busho,
                        rem_battle=busho, rem_friend=friend, rem_help=help_flag, rem_evo=busho)
            self.post("request_remote_set", **sent)
            self.post("request_option_set", awake_picture=1)
            data = self.post("request_remote_get", get_user_id=-1)
            self.assertEqual({key: data[key] for key in sent}, sent)
            self.assertEqual(self.post("request_remote_get", "2", get_user_id=-1), other)

    def test_mypage_restores_seen_battle_and_formation_topics(self):
        # GlobalWork.TutorialTopics.BATTLE = 1, FORMATION = 8.
        for mask in (1, 9, 9):
            self.post("request_update_tutorial_topics", saw_tutorial_topics=mask)
            self.assertEqual(self.post("request_mypage")["saw_tutorial_topics"], mask)

    def add_twins(self):
        for serial in (7, 8):
            unit = character_definitions.stock_character(self.catalog, 89, serial, db=self.db)
            character_inventory.grant(self.db, "1", unit)

    def twins(self):
        return {row["serial_no"]: row for row in self.post("request_stock")["stock_array"]
                if row["char_id"] == 89}

    def test_favorites_toggle_only_selected_copy_in_detail_and_waiting_room(self):
        self.add_twins()
        selected = self.twins()[7]
        for uid, value in ((selected["uid"], 1), (0, 0)):
            row = dict(chara_id=89, serial_no=7, uid=uid, favorites=value)
            self.post("request_update_favorites_user_stock",
                      chara_list=json.dumps([row]), isStorageRoom=False)
            self.assertEqual({sn: unit["favorites"] for sn, unit in self.twins().items()},
                             {7: value, 8: 0})

    def test_viewing_one_new_copy_only_clears_its_badge(self):
        self.add_twins()
        self.assertTrue(all(row["new_flag"] for row in self.twins().values()))
        row = dict(chara_id=89, serial_no=8, uid=0)
        self.post("request_update_newflag_user_stock",
                  chara_list=json.dumps([row]), isStorageRoom=False)
        self.assertEqual({sn: unit["new_flag"] for sn, unit in self.twins().items()},
                         {7: True, 8: False})
