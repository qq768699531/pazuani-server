"""Published v63000 requests. Client evidence in docs/V63000_TDD.md."""

import json

import character_definitions
import character_inventory
from backend.test import fixtures, test_simulated_routes


class ClientContractTests(test_simulated_routes.SignedRequestCase):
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
