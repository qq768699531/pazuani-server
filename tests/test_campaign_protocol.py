"""v63000 ordinary battle from a new server with no other players."""

import tempfile

import database.core
import database.player
from game import character_definitions, character_inventory
from tests.mysql_instance import test_db
from tests.test_simulated_routes import SignedRequestCase


class CampaignProtocolTests(SignedRequestCase):
    def setUp(self):
        self.db = test_db(self.enterContext(tempfile.TemporaryDirectory()))
        database.player.initialize_saves(self.db)
        self.config = (b"local-cipher", b"local-signature", 63000)
        self.placeholder_defaults = False
        self.catalog = character_definitions.load(self.db)
        character_inventory.acquire_starter(self.db, "1", 0, 1, self.catalog)
        database.player.mark_tutorial_complete(self.db, "1")

    def test_empty_server_can_select_a_row_and_finish_without_an_extra_unit_or_points(self):
        stage, = self.post("request_mypage_stage", cam_mode=False, adv_event_mode=False)["stage_array"]
        area, = self.post("request_mypage_area", stage_id=stage["stage_id"], cam_mode=False)["area_array"]
        args = dict(area_id=area["area_id"], cam_mode=False)
        self.post("request_mypage_battle_start", **args)
        self.post("request_adv_part_data", adv_part_id=stage["adv_part_id"], area_id=area["area_id"])
        self.assertEqual(self.post("request_my_friend_data")["friendList"], [])
        solo, = self.post("request_battle_friend_list", big_boss=True)["drawList"]
        self.assertEqual((solo["param"]["friend_id"], solo["point"], solo["use_timer"]), (-1, 0, 0))
        raid = self.post("request_battle_compo", help=-1, discovery=0, big_boss=True)
        self.assertEqual(raid["equip_array"][5]["char_id"], -1)
        rows = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        self.assertEqual(len(rows), 1, "MyPageBattleFriendListTask requires a selectable row")
        row, = rows
        helper = row["param"]["friend_id"]
        self.assertEqual((helper, row["point"], row["wanderer"]), (-1, 0, False))
        self.assertEqual(row["param"]["name"], "助っ人無し")
        self.post("request_user_item")
        self.post("request_chara_boost_data")
        party = self.post("request_battle_compo", help=helper, discovery=0, big_boss=False)
        # GamePause.Init reads both indices directly, including when solo.
        self.assertEqual(len(party["equip_array"]), 6)
        self.assertEqual(party["equip_array"][5]["char_id"], -1)
        self.assertEqual(party["equip_array"][5], party["equip_array"][4])
        self.assertEqual(party["help_user_level"], 0)
        self.assertEqual(row["param"]["equip"], party["equip_array"][0])
        self.post("request_battleSeq", help_user_id=helper, **args)
        self.post("request_useStamina", use_stamina=-1, **args)
        bonus = dict(myId=1, tgtId=helper, isFriend=not row["wanderer"], point=row["point"])
        self.post("request_support_bonus", **bonus, expected=400)
        self.post("request_battle_clr", btlclr_json='{"area_id":2001}', b_survival=0,
                  b_sugoroku=0, sugoroku_id=0, puzzle_mission_clear_num=0, medal_boost_rate=1)
        self.post("request_mission_update_battle_param", max_chain_num=3, sp_attack_num=1,
                  enemy_dead_num=3, defeat_enemy_array=[], delete_block_fire_num=12,
                  delete_block_ice_num=0, delete_block_storm_num=0, delete_block_holy_num=0,
                  delete_block_magic_num=0, delete_block_life_num=0)
        for changes in (dict(tgtId=0), dict(tgtId=-2), dict(point=5), dict(isFriend=False)):
            self.post("request_support_bonus", **dict(bonus, **changes), expected=400)
        self.assertEqual(self.post("request_support_bonus", **bonus),
                         dict(friend_p_add=0, friend_p_new=0, friend_p_max=99999))
        self.post("request_support_bonus", **bonus, expected=400)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 2)
        self.assertEqual(self.post("request_support_notice")["getPoint"], 0)
        self.assertEqual(self.post("request_my_friend_data")["friendList"], [])
        with database.core.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM player_saves").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM friend_ids").fetchone()[0], 0)

    def test_story_clear_does_not_create_an_ordinary_solo_receipt(self):
        self.post("request_battleSeq", cam_mode=True, area_id=101, help_user_id=-1)
        self.post("request_battle_clr", btlclr_json='{"area_id":101}', b_survival=0,
                  b_sugoroku=0, sugoroku_id=0, puzzle_mission_clear_num=0, medal_boost_rate=1)
        self.post("request_support_bonus", myId=1, tgtId=-1, point=0, isFriend=True, expected=400)
