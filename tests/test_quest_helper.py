"""Signed exploration requests carry the borrowed leader and awakening rank."""

from database.activities import Activities
from tests import inventory_fixtures
from database import accounts, core
from game import character_definitions, grace
from tests.test_board_events import BoardEventCase


class QuestHelperTests(BoardEventCase):
    def test_two_encounters_with_one_selection_accept_the_visible_points_but_only_pay_once(self):
        with core.transaction(self.db, Activities) as tx:
            accounts.ensure_account(tx, 8)
        self.act("quest_init")
        row, = self.act("battle_friend_list", big_boss=False)["drawList"]
        self.assertEqual(row["point"], 5)
        ally = dict(helper_id=8, help_chara_id=1, help_chara_awake=0)
        self.act("quest", **ally)
        bonus = dict(myId=7, tgtId=8, isFriend=False, point=5)
        start = dict(help_user_id=8, cam_mode=True, em_quest_id=1)
        for old, y, kind in [(101, 102, -1), (102, 101, -1), (101, 100, 13), (100, 99, 29)]:
            self.act("quest_user_move", quest_id=1, map_id=1, is_return=False)
            self.act("quest_user_update", quest_id=1, map_id=1, old_pos_id_x=36, old_pos_id_y=old,
                     pos_id_x=36, pos_id_y=y, help_user_id=8, help_chara_id=1, help_chara_awake=0,
                     obj_type=kind, param1=int(kind > 0), search_point_id_list="[1]", set_hp_rate=1.0,
                     is_warp=False, is_symbol_encount=kind == 29)
            if y not in (101, 99):
                continue
            if y == 101:
                self.act("quest_event_start", **start, ene_encount_table_id=1)
            else:
                self.act("quest_event_start_symbol_encount", **start, map_id=1,
                         pos_id_x=36, pos_id_y=99, obj_type=29)
            result = self.clear(62004)
            self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=y == 99,
                     obj_type=kind, set_hp_rate=1.0)
            self.act("support_bonus", **dict(bonus, point=4), expected=400)
            self.assertEqual(self.act("support_bonus", **bonus)["friend_p_add"], 5 if y == 101 else 0)
            self.assertEqual(self.clear(62004), result)
            self.act("support_bonus", **bonus, expected=400)
            self.act("quest_init")
            self.act("quest", **ally)
        self.assertEqual(self.act("support_notice", "8")["getPoint"], 5)

    def test_wanderer_remains_selected_on_quest_resume_after_list_refresh(self):
        from unittest.mock import patch

        with core.transaction(self.db, Activities) as tx:
            accounts.ensure_account(tx, 8)
        self.act("quest_init")
        row, = self.act("battle_friend_list", big_boss=False)["drawList"]
        self.assertTrue(row["wanderer"])
        self.assertEqual(row["param"]["friend_id"], 8)
        self.act("quest", helper_id=8, help_chara_id=1, help_chara_awake=0)
        with patch.object(Activities, "wanderers", return_value=[]):
            self.act("battle_friend_list", big_boss=False)
        restored = dict(helper_id=8, help_chara_id=0, help_chara_awake=0)
        self.act("quest", **restored)
        self.act("quest_charge", quest_id=1, **restored)
        self.act("use_bp_quest", **restored)
        self.act("quest", helper_id=-1, help_chara_id=0, help_chara_awake=0)
        self.act("quest", **restored, expected=2502)

    def borrow(self, char_id):
        unit = character_definitions.stock_character(self.catalog, char_id, db=self.db)
        inventory_fixtures.grant(self.db, "8", unit)
        self.act("equip", "8", equip_tbl_id=0, tbl_id0_id0=char_id, tbl_id0_sn0=0)
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)
        return dict(helper_id=8, help_chara_id=char_id, help_chara_awake=0)

    def test_walk_plus_applies_to_both_preview_and_payment(self):
        ally = self.borrow(8375)  # No.5649, ウォークプラス LV4
        before = self.bp()
        self.assertEqual(self.act("quest_charge", quest_id=1, **ally)["bonus_step"], 4)
        self.act("use_bp_quest", **ally)
        self.act("use_bp_quest", **ally)
        self.assertEqual(self.act("quest", **ally)["quest_player"]["remaining_step_num"], 23)
        self.act("use_bp_quest", **ally, expected=2502)
        self.assertEqual(self.bp(), before - 2)

    def test_resumed_quest_keeps_the_validated_friend_when_client_loses_leader_fields(self):
        ally = self.borrow(8375)
        restored = dict(helper_id=8, help_chara_id=0, help_chara_awake=0)
        self.act("quest_init")
        self.act("quest", **restored, expected=2502)
        self.act("quest", **ally)
        self.act("quest_user_update", quest_id=1, map_id=1, old_pos_id_x=36, old_pos_id_y=101,
                 pos_id_x=36, pos_id_y=100, obj_type=13, param1=1, set_hp_rate=1.0,
                 search_point_id_list="[1,5]", help_user_id=8, help_chara_id=8375, help_chara_awake=0)
        self.act("quest_user_move", map_id=1, quest_id=1, is_return=False)
        self.act("quest_user_update", quest_id=1, map_id=1, old_pos_id_x=36, old_pos_id_y=100,
                 pos_id_x=36, pos_id_y=99, obj_type=29, param1=21, set_hp_rate=1.0, is_symbol_encount=True,
                 search_point_id_list="[1]", help_user_id=8, help_chara_id=8375, help_chara_awake=0)
        guard = self.act("quest_event_start_symbol_encount", help_user_id=8, cam_mode=True,
                         em_quest_id=1, map_id=1, pos_id_x=36, pos_id_y=99, obj_type=29)
        key = guard["m_battle_sequence"]["return_key"]
        self.assertTrue(self.act("battle_return_check", return_key=key)["battle"])
        self.act("quest_user_update_symbol_encount", map_id=1, quest_id=1, pos_id_x=36,
                 pos_id_y=99, obj_type=29, damage=0)
        self.act("quest_init")
        self.assertEqual(self.act("quest", **restored)["quest_player"]["remaining_step_num"], 3)
        self.act("quest", **dict(restored, help_chara_awake=1), expected=2502)
        self.assertEqual(self.act("quest_charge", quest_id=1, **restored)["bonus_step"], 4)
        before = self.bp()
        self.act("use_bp_quest", **restored)
        self.assertEqual(self.bp(), before - 1)
        self.act("quest_user_move", map_id=1, quest_id=1, is_return=False)
        self.act("quest_user_update", quest_id=1, map_id=1, old_pos_id_x=36, old_pos_id_y=99,
                 pos_id_x=36, pos_id_y=100, obj_type=-1, param1=0, set_hp_rate=1.0,
                 search_point_id_list="[1]", help_user_id=8, help_chara_id=0, help_chara_awake=0)
        self.assertEqual(self.act("quest")["quest_player"]["remaining_step_num"], 11)
        self.act("quest", **restored, expected=2502)
        self.act("quest", **ally)
        self.act("equip", "8", equip_tbl_id=0, tbl_id0_id0=1, tbl_id0_sn0=0)
        self.act("quest", **restored, expected=2502)

    def test_borrowed_leader_xp_stays_at_battle_start_on_retry(self):
        ally = character_definitions.stock_character(self.catalog, 5, db=self.db)
        ally.update(grace_num=1, grace=[grace.ability(1, 10, kind="xp")])
        inventory_fixtures.grant(self.db, "8", ally)
        self.act("equip", "8", equip_tbl_id=0, tbl_id0_id0=5, tbl_id0_sn0=0)
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)
        self.quest_step(36, 100, 13)
        self.quest_step(36, 99, 29, is_symbol_encount=True, help_user_id=8, help_chara_id=5, help_chara_awake=0)
        request = dict(help_user_id=8, cam_mode=True, em_quest_id=1,
                       map_id=1, pos_id_x=36, pos_id_y=99, obj_type=29)
        seq = self.act("quest_event_start_symbol_encount", **request)
        self.act("equip", "8", equip_tbl_id=0, tbl_id0_id0=1, tbl_id0_sn0=0)
        self.assertEqual(self.act("quest_event_start_symbol_encount", **request), seq)
        result = self.clear(62004)
        self.assertEqual(result["get_exp"], 16500)
        self.assertEqual(self.clear(62004), result)

    def test_reselecting_quest_from_helper_list_keeps_the_original_entry(self):
        before = self.bp()
        for _ in range(2):
            self.assertEqual(self.act("quest_init"), dict(map_id=1, is_outside_period=False))
            self.assertTrue(self.act("battle_friend_list", big_boss=False)["drawList"])
        player = self.act("quest", helper_id=-1, help_chara_id=0, help_chara_awake=0)["quest_player"]
        self.assertEqual((player["pos_id_x"], player["pos_id_y"], player["remaining_step_num"],
                          player["search_point"], sum(player["key_num_array"])), (36, 101, 5, 0, 0))
        self.assertEqual(self.bp(), before)

    def test_only_verified_borrowed_leader_can_authorize_water_steps(self):
        ally = self.borrow(8685)
        with core.transaction(self.db, Activities) as tx:
            tx.put("7", "quest.current_map", 3)
            tx.put("7", "quest.1.3.pos_id_x", 103)
            tx.put("7", "quest.1.3.pos_id_y", 108)
        self.assertEqual(self.act("quest", **ally)["quest_player"]["movable_flag_array"], [1])
        for invalid in (dict(help_chara_id=1), dict(help_chara_awake=1), dict(helper_id=7),
                        dict(helper_id=99), dict(helper_id=True)):
            self.act("quest", **(ally | invalid), expected=2502)
        walk = dict(quest_id=1, map_id=3, old_pos_id_x=103, old_pos_id_y=108, pos_id_x=103,
                    pos_id_y=109, obj_type=-1, param1=0, set_hp_rate=1.0, search_point_id_list="[1]")
        self.act("quest_user_update", **walk, expected=2502)
        self.act("quest_user_update", **walk, help_user_id=8, help_chara_id=8685, help_chara_awake=0)
        player = self.act("quest", **ally)["quest_player"]
        self.assertEqual((player["pos_id_y"], player["remaining_step_num"]), (109, 4))
        self.act("equip", "8", equip_tbl_id=0, tbl_id0_id0=1, tbl_id0_sn0=0)
        self.act("quest", **ally, expected=2502)
        self.assertEqual(self.act("quest")["quest_player"]["movable_flag_array"], [])

    def test_quote_rejects_a_changed_leader_before_spending_battle_points(self):
        ally = self.borrow(8375)
        before = self.bp()
        self.act("quest_charge", quest_id=1, **ally)
        self.act("equip", "8", equip_tbl_id=0, tbl_id0_id0=1, tbl_id0_sn0=0)
        self.act("use_bp_quest", **ally, expected=2502)
        self.act("use_bp_quest", expected=2502)
        self.assertEqual(self.bp(), before)
        self.assertEqual(self.act("quest")["quest_player"]["remaining_step_num"], 5)
