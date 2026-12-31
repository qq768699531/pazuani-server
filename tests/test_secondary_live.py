"""v63000 signed calls without the fixture-only whitelist patch."""
from game import character_inventory
from database.character import CharacterInventoryTransaction
from database.activities import Activities
import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from tests import inventory_fixtures, player_fixtures
from database import core
from game import missions, wallet
from tests import fixtures, test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase


class AccountAndInventoryTests(SignedRequestCase):

    def test_social_reads_and_recorded_invites_do_not_create_friends(self):
        code = self.post("request_invite_code", "guest")["user_id"]
        self.assertEqual(code, self.post("request_invite_code", "guest")["user_id"])
        self.assertEqual(self.post("request_invitecode_check", invite_code=str(code)), {"result": 0})
        self.assertEqual(self.post("request_invitecode_check", "guest", invite_code=str(code)), {"result": 1})
        team = self.post("request_teaminfo", tgt_user_id=code)
        self.assertEqual(team["equip_array"][0]["char_id"], 89)
        with patch("game.server_clock.unix_seconds", return_value=1770000000) as now:
            def record(ids):
                return self.post("request_moba_req", mobafriend=json.dumps(ids))["moba_num"]
            self.assertEqual(record([2, code, code]), 2)
            self.assertEqual(record([2, 3]), 3)
            self.assertEqual(record([2, 3]), 3)
            self.post("request_moba_req", mobafriend="[true]", http=400)
            now.return_value += 86400
            self.assertEqual(record([3]), 1)
        self.assertEqual(self.post("request_my_friend_data")["friendList"], [])

    def test_settings_and_read_only_character_lookup(self):
        stock = self.post("request_stock")
        self.post("request_user_stock_chara_setting_update", em_id=41, auto_sell=True, auto_awake=False)
        flags = self.post("request_user_stock_chara_setting_get", em_id=41, serial_no=0)
        self.assertTrue(flags["auto_sell"])
        self.post("request_user_stock_chara_setting_update", em_id=41, auto_sell=True, auto_awake=True, http=400)
        self.assertEqual(self.post("request_CharaParameter", em_id=73)["em_id"], 73)
        self.post("request_CharaParameter", em_id=99999, expected=400)
        self.assertEqual(self.post("request_syn_cam")["rate"], 1)
        self.assertEqual(self.post("request_stock"), stock)

    def test_ticket_draw_applies_current_settings_to_each_new_card_once(self):
        fixtures.open_pool(self.db, "sengoku", [41])
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", 24, "戦国絵巻", 2, 1)
        self.catalog[41]["param"].update(anitama=3, anitama_awake=5)
        self.catalog[41]["awake_param"]["sell"] = 120
        self.post("request_user_stock_chara_setting_update", em_id=41, auto_sell=True, auto_awake=False)
        before = wallet.balance(self.db, "1")
        args = dict(gacha_id=28, use_item=1, num=1, app_time=-1)
        def draw(key):
            return self.post("request_friend_gacha", local_request_id=key, **args)["chara_array"]
        sale = draw("sell")
        self.assertEqual([c["auto_sell_awake_ret"] for c in sale], [True] * 3)
        self.assertEqual(len({c["serial_no"] for c in sale}), 3)
        self.post("request_user_stock_chara_setting_update", em_id=41, auto_sell=False, auto_awake=True)
        self.assertEqual(draw("sell"), sale)
        self.assertEqual(wallet.balance(self.db, "1")["money"], before["money"] + 360)
        self.assertEqual([c["awake_param"]["lv"] for c in sale], [1, 1, 1])
        self.assertEqual(wallet.balance(self.db, "1")["anitama"], before["anitama"] + 9)
        awake = draw("awake")
        self.assertEqual([c["auto_sell_awake_ret"] for c in awake], [True] * 3)
        only, = self.post("request_stock")["stock_array"]
        # This fixture starts at awakening 1. Each of three level-1 copies adds 2.
        self.assertEqual((only["serial_no"], only["awake_param"]["lv"]), (0, 7))

    def test_omaneko_takeru_can_select_collaboration_portrait_without_awakening(self):
        from game import character_definitions
        definitions = character_definitions.load(self.db)
        hero, = [row for row in definitions.values() if row["model_id"] == 5379]
        key = hero["id"]
        self.catalog[key] = hero
        unit = character_definitions.stock_character(definitions, key, db=self.db)
        inventory_fixtures.grant(self.db, "1", unit)
        target = dict(em_id=key, serial_no=0)
        options = self.post("request_chara_costume_list", **target, awake=0)
        self.assertEqual(options["costume_change_price"], 200)
        self.assertEqual(options["modelIdList"], [5378, 305378])
        self.give_costume_tickets()
        self.post("request_costume_change", **target, costume_change_id=305378)
        cards = self.post("request_stock")["stock_array"]
        card, = [row for row in cards if row["char_id"] == key]
        self.assertEqual(card["costume_change_id"], 305378)
        self.assertEqual(card["awake_param"]["awake_model_id"], 0)
        self.post("request_costume_change_cancel", **target)
        self.assertEqual(self.post("request_chara_costume_list", **target, awake=0)["costume_change_id"], -1)

    def test_verified_appearance_levels_and_shared_costume_on_signed_routes(self):
        from game import character_definitions

        seed = character_definitions.load(self.db)
        cases = [(5102, 50, 5103), (5265, 31, 305265), (5383, 16, 305383), (5384, 16, 305384)]
        for key, level, model in cases:
            self.catalog[key] = seed[key]
            for serial in (0, 1):
                unit = character_definitions.stock_character(seed, key, serial, db=self.db)
                unit["awake_param"]["lv"] = level - 1 + serial
                inventory_fixtures.grant(self.db, "1", unit)
            options = self.post("request_chara_costume_list", em_id=key, serial_no=1, awake=level)
            self.assertEqual(options["modelIdList"], [key - 1])
        for key in (9303, 9304):
            self.catalog[key] = seed[key]
            inventory_fixtures.grant(self.db, "1", character_definitions.stock_character(seed, key, db=self.db))
            options = self.post("request_chara_costume_list", em_id=key, serial_no=0, awake=0)
            self.assertEqual(options["modelIdList"], [key - 1, 309303])
        self.give_costume_tickets()
        self.post("request_costume_change", em_id=9303, serial_no=0, costume_change_id=309303)
        cards = {(u["char_id"], u["serial_no"]): u for u in self.post("request_stock")["stock_array"]}
        for key, _, model in cases:
            self.assertEqual(cards[key, 0]["awake_param"]["awake_model_id"], 0)
            self.assertEqual(cards[key, 1]["awake_param"]["awake_model_id"], model - 1)
        self.assertEqual(cards[9303, 0]["costume_change_id"], 309303)
        self.assertEqual(cards[9304, 0]["costume_change_id"], -1)

    def test_costume_change_and_cancel_require_owned_instance_and_offered_art(self):
        target = dict(em_id=41, serial_no=0)
        self.catalog[41]["costume_model_id"] = 300017
        self.catalog[41]["awake_model_id"] = 27
        def options():
            return self.post("request_chara_costume_list", **target, awake=0)
        self.assertEqual(options()["modelIdList"], [16, 300016])
        change = dict(**target, costume_change_id=300016)
        self.assertEqual(options()["costume_change_ticket"], 0)
        self.post("request_costume_change", **change, expected=400)
        self.assertEqual(options()["costume_change_id"], -1)
        self.give_costume_tickets(count=2)
        self.assertEqual(options()["costume_change_ticket"], 2)
        self.post("request_costume_change", **target, costume_change_id=16, expected=400)
        self.post("request_costume_change", **target, costume_change_id=26, expected=400)
        self.post("request_costume_change", em_id=73, serial_no=0, costume_change_id=27, expected=400)
        self.assertEqual(options()["costume_change_ticket"], 2)
        self.post("request_costume_change", **change)
        self.post("request_costume_change", **change, session_id="retry")
        self.assertEqual(options()["costume_change_id"], 300016)
        self.assertEqual(options()["costume_change_ticket"], 1)
        self.post("request_costume_change_cancel", **target)
        self.assertEqual(options()["costume_change_id"], -1)
        self.assertEqual(options()["costume_change_ticket"], 1)
        self.post("request_costume_change", **change)
        self.assertEqual(options()["costume_change_ticket"], 0)

    def test_grace_synthesis_flag_does_not_turn_an_ordinary_card_into_a_fox(self):
        unit = self.post("request_stock")["stock_array"][0]
        with core.transaction(self.db, CharacterInventoryTransaction) as tx:
            main = character_inventory.stock_instance(tx, "1", 41, 0)
            main.update(grace_num=2, grace=[])
            tx.update_character("1", 41, 0, main)
        for sn in (1, 2):
            inventory_fixtures.grant(self.db, "1", dict(main, serial_no=sn, isGraceSynthesis=True,
                                      grace=[{"em_grace_id": sn}]))
        target = dict(chara_id=unit["char_id"], chara_serial_no=0)
        pair = dict(fox_chara_id1=41, fox_chara_serial_no1=1, fox_chara_id2=41, fox_chara_serial_no2=2)
        self.post("request_grace_hoju_synthesis", **target, **pair, grace_id_array="[1,2]", expected=400)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 3)


class MissionTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    @staticmethod
    def page_request(info):
        fields = {key: info[key] for key in (
            "em_difficulty", "em_special_mission_id", "em_mission_line", "em_reward_line1",
            "em_reward_line3", "em_reward_line5", "em_reward_complete", "em_mission_complete",
            "em_mission_complete_num")}
        fields["em_new_sheet"] = 0
        for i, state in enumerate(info["em_mission_line_status"]):
            fields[f"em_mission_line_status_{i}"] = 2 if state else 0
        return fields

    @staticmethod
    def cell_request(cell):
        return {key: cell[key] for key in (
            "em_difficulty", "em_pos_no", "em_mission_id", "em_mission_type", "em_mission_value",
            "em_mission_quota", "em_mission_clear", "em_mission_reward")}

    def clear(self, **values):
        self.post("request_battleSeq", area_id=2001, cam_mode=False, help_user_id=0)
        self.post("request_useStamina", area_id=2001, cam_mode=False, use_stamina=-1)
        self.post("request_battle_clr", btlclr_json='{"area_id":2001}', b_survival=0,
                  b_sugoroku=0, sugoroku_id=0, puzzle_mission_clear_num=0, medal_boost_rate=1.0)
        report = {key: values.get(key, 0) for key, _, _ in missions.GOALS}
        def send(_):
            self.post("request_mission_update_battle_param", **report, defeat_enemy_array=[])
        with ThreadPoolExecutor(2) as workers:
            list(workers.map(send, range(2)))
        return self.post("request_mission")

    def test_progress_comes_from_paid_clear_and_mail_can_only_be_claimed_once(self):
        self.assertEqual(self.post("request_mission")["m_user_data"][0]["em_mission_line"], 0)
        self.post("request_mission_userdata_update", em_difficulty=1, em_mission_line=8, expected=400)
        self.post("request_mission_element_data_update", em_pos_no=0, em_mission_id=1,
                  em_mission_value=999, expected=400)
        sheet = self.clear(max_chain_num=3, sp_attack_num=1, enemy_dead_num=3, delete_block_ice_num=2)
        self.assertEqual(sheet["m_user_data"][0]["em_mission_line"], 1)
        self.assertEqual(sheet["m_user_mission_data"][4]["em_mission_value"], 2)
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 1)
        self.assertGreater(self.post("request_mail_all_open")["money"], 0)
        after = wallet.balance(self.db, "1")
        self.assertEqual(self.post("request_mail_all_open")["money"], 0)
        self.assertEqual(wallet.balance(self.db, "1"), after)
        sheet = self.clear(max_chain_num=2, delete_block_ice_num=3)
        self.assertEqual(sheet["m_user_mission_data"][0]["em_mission_value"], 3)
        self.assertEqual(sheet["m_user_mission_data"][4]["em_mission_value"], 5)
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 0)

    def test_animated_line_is_acknowledged_once_and_stays_seen_after_another_battle(self):
        page = self.clear(max_chain_num=3, sp_attack_num=1, enemy_dead_num=1)
        info, = page["m_user_data"]
        self.assertEqual(info["em_mission_line_status"], [1] + [0] * 7)
        fields = self.page_request(info)
        forged = self.cell_request(page["m_user_mission_data"][0]) | {"em_mission_reward": 1}
        self.post("request_mission_element_data_update", **forged, expected=400)
        for _ in range(2):
            self.post("request_mission_userdata_update", **fields)
            for cell in page["m_user_mission_data"]:
                self.post("request_mission_element_data_update", **self.cell_request(cell))
        acknowledged = self.post("request_mission")["m_user_mission_data"]
        self.assertEqual([cell["em_mission_reward"] for cell in acknowledged], [1]*3 + [0]*6)
        self.post("request_mission_userdata_update", **(fields | {"em_mission_line_status_1": 2}), expected=400)
        self.post("request_mission_userdata_update", **(fields | {"em_mission_line_status_0": 0}), expected=400)
        self.assertEqual(self.post("request_mission")["m_user_data"][0]["em_mission_line_status"], [2]+[0]*7)
        second = self.clear(delete_block_fire_num=5, delete_block_ice_num=5, delete_block_storm_num=5)
        self.assertEqual(second["m_user_data"][0]["em_mission_line_status"], [2, 1]+[0]*6)
        self.post("request_mission_userdata_update", **self.page_request(second["m_user_data"][0]))
        for cell in second["m_user_mission_data"]:
            self.post("request_mission_element_data_update", **self.cell_request(cell))
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 1)

    def test_completed_sheet_reissues_once_with_a_new_identity(self):
        sheet = self.clear(**{key: quota for key, _, quota in missions.GOALS})
        info = sheet["m_user_data"][0]
        self.assertEqual((info["em_mission_line"], info["em_mission_complete"]), (8, 1))
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 4)
        cell = sheet["m_user_mission_data"][0]
        self.assertEqual((cell["em_mission_clear"], cell["em_mission_reward"]), (1, 0))
        fields = self.page_request(info)
        self.post("request_mission_userdata_update", **fields)
        for item in sheet["m_user_mission_data"]:
            self.post("request_mission_element_data_update", **self.cell_request(item))
        self.assertEqual(self.post("request_mission")["m_user_mission_data"][0]["em_mission_reward"], 1)
        for mode in (0, 2):
            self.post("request_mission_cancel_sheet", difficulty=1, mode=mode, expected=400)
        self.post("request_mission_cancel_sheet", difficulty=1, mode=1)
        new = self.post("request_mission")["m_user_data"][0]
        self.assertNotEqual(info["em_special_mission_id"], new["em_special_mission_id"])
        self.assertEqual(new["em_mission_line"], 0)
        self.post("request_mission_userdata_update", **fields, expected=400)
        self.post("request_mission_element_data_update", **self.cell_request(cell), expected=400)
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 4)
