"""Signed guard battles on the bundled exploration course."""

from database import core
from database.activities import Activities

from tests.test_board_events import BoardEventCase


class QuestRecruits(BoardEventCase):
    def approach(self, map_id):
        with core.transaction(self.db, Activities) as tx:
            tx.put("7", "quest.current_map", map_id)
        color = (map_id - 1) % 5
        for kind in (13 + color, 29 + color):
            quest = self.act("quest")
            player = quest["quest_player"]
            target, = (o for o in quest["quest_map_obj"] if o["type"] == kind)
            cell = dict(map_id=map_id, pos_id_x=target["pos_id_x"], pos_id_y=target["pos_id_y"], obj_type=kind)
            self.act("quest_user_update", quest_id=1, old_pos_id_x=player["pos_id_x"], old_pos_id_y=player["pos_id_y"],
                     is_symbol_encount=kind == 29 + color, search_point_id_list="[1]", set_hp_rate=1.0, **cell)
        return dict(help_user_id=-1, cam_mode=True, em_quest_id=1, **cell)

    def start_guard(self, payload, **kwargs):
        return self.act("quest_event_start_symbol_encount", **payload, **kwargs)

    def test_battle_results_do_not_invent_guaranteed_recruits(self):
        args = self.approach(1)
        battle = self.start_guard(args)
        self.assertEqual(self.start_guard(args), battle)
        wave, = battle["m_battle_sequence"]["battle_sequence"]
        guard, = wave["slot_array"]
        self.assertEqual(guard["param"]["em_hpnow"], 9999)
        self.assertEqual(wave["drop_array"], [])
        result = self.clear(62004)
        self.assertEqual(result, self.clear(62004))
        self.assertEqual((result["get_money"], result["get_exp"]), (100000, 15000))
        self.assertEqual(result["chara_array"], [])
        self.assertIsNone(result["stage_clr_bonus"])
        report = self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=True,
                          obj_type=29, set_hp_rate=0.85)
        self.assertEqual(report["get_search_point"], 300)
        self.start_guard(args, expected=2502)
        self.quest_step(36, 100)
        self.act("quest_event_start", em_quest_id=1, help_user_id=-1, cam_mode=True, ene_encount_table_id=1)
        result = self.clear(62004)
        self.assertEqual((result["get_money"], result["get_exp"]), (1500, 675))
        self.assertEqual(result["chara_array"], [])
        report = self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=False, set_hp_rate=0.75)
        self.assertEqual(report["get_search_point"], 50)

    def test_recorder_milestone_is_mailed_once_and_carries_to_next_map(self):
        with core.transaction(self.db, Activities) as tx:
            tx.put("7", "quest.1.1.search_point", 9730)
        self.start_guard(self.approach(1))
        self.clear(62004)
        data = dict(quest_id=1, is_symbol_encount=True, obj_type=29, set_hp_rate=0.8)
        report = self.act("quest_user_update_for_result", **data)
        self.assertEqual(report["search_point_total_before"], 9734)
        self.assertEqual(report["reward_param"][0]["search_point"], 10000)
        self.assertEqual(self.act("quest_user_update_for_result", **data), report)
        self.assertEqual(self.act("num_stock_chara")["num"], 1)
        letter, = self.act("mail_list", page=1)["mailList"]
        for _ in range(2):
            self.act("mail_open", uid=letter["uid"])
        with core.transaction(self.db, Activities, write=False) as tx:
            self.assertEqual(tx.ownership("7")[9814], 1)
        self.act("quest_open_door", quest_id=1, map_id=1, pos_id_x=35, pos_id_y=99, obj_type=8)
        self.quest_step(35, 99)
        self.quest_step(34, 99, 19)
        total = self.act("quest")["quest_player"]["search_point"]
        self.assertEqual(self.act("quest_init")["map_id"], 2)
        self.assertEqual(self.act("quest")["quest_player"]["search_point"], total)

    def test_bag_threshold_delivers_all_attachments_once(self):
        with core.transaction(self.db, Activities) as tx:
            tx.put("7", "quest.1.1.search_point", 87997)
        reward = self.quest_step(36, 100, 13)
        self.assertEqual(reward["reward_param"], [dict(search_point=88000, reward_name="福袋×1")])
        letters = self.act("mail_list", page=1)["mailList"]
        self.assertEqual(len(letters), 3)
        for letter in letters:
            self.act("mail_open", uid=letter["uid"])

    def test_rainbow_box_stays_in_treasure_until_claim_and_never_rolls_a_second_card(self):
        self.act("quest")
        self.quest_step(36, 102)
        self.quest_step(36, 103)
        page = self.act("quest")
        box, = [o for o in page["quest_map_obj"] if o["type"] == 6]
        self.assertEqual((box["pos_id_x"], box["pos_id_y"], box["param2"]), (37, 103, 8852))
        send = dict(quest_id=1, send_user_id=7, obj_uid=box["uid"], em_item_type=1,
                    em_id=8852, em_num=1, em_level=1, em_awake=0)
        self.act("quest_user_add_present", **(send | dict(em_id=791)), expected=2502)
        self.quest_step(37, 103, 6, expected=2502)
        first = self.act("quest_user_add_present", **send)
        self.assertFalse(first["is_not_add"])
        self.assertTrue(self.act("quest_user_add_present", **send)["is_not_add"])
        self.quest_step(37, 103, 6)
        page = self.act("quest")
        item, = page["quest_present"]
        self.assertEqual((item["isMoney"], item["num"]), (False, 1))
        self.assertEqual(page["quest_player"]["search_point"], 3)
        self.assertEqual(self.act("num_stock_chara")["num"], 1)
        ids = str([item["uid"]])
        self.act("quest_user_get_present", uid_list=ids)
        self.act("quest_user_get_present", uid_list=ids, expected=2502)
        with core.transaction(self.db, Activities, write=False) as tx:
            self.assertEqual(tx.ownership("7")[8852], 1)

    def test_branch_guard_has_its_own_payout_and_does_not_unlock_the_gate(self):
        self.quest_step(36, 102)
        self.quest_step(36, 103)
        self.quest_step(35, 103, 30, is_symbol_encount=True)
        battle = self.start_guard(dict(help_user_id=-1, cam_mode=True, em_quest_id=1, map_id=1,
                                       pos_id_x=35, pos_id_y=103, obj_type=30))
        guard, = battle["m_battle_sequence"]["battle_sequence"][0]["slot_array"]
        self.assertEqual(guard["param"]["em_hpnow"], 99999)
        result = self.clear(62004)
        self.assertEqual((result["get_money"], result["get_exp"]), (1000000, 170000))
        report = self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=True,
                          obj_type=30, set_hp_rate=0.9)
        self.assertEqual(report["get_search_point"], 1000)
        remaining = {o["type"] for o in self.act("quest")["quest_map_obj"]}
        self.assertNotIn(30, remaining)
        self.assertTrue({8, 29, 31} <= remaining)
