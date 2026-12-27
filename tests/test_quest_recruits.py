"""Signed guard battles on the bundled exploration course."""

import database.activities
import database.gacha
from game import gacha
from tests.test_board_events import BoardEventCase


class QuestRecruits(BoardEventCase):
    def approach(self, map_id):
        with database.activities.transaction(self.db) as tx:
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

    def test_each_escort_shows_one_matching_daruma_and_grants_once_with_the_material(self):
        books = (5918, 5071, 4838, 5384, 5649, 5919, 5553, 6771, 4730, 5554, 5920, 5704, 4839, 6772, 5924)
        for stage, number in enumerate(books, 1):
            with self.subTest(stage=stage):
                args = self.approach(stage)
                battle = self.start_guard(args)
                self.assertEqual(self.start_guard(args), battle)
                previews = battle["m_area_param"]["battle_array"]
                self.assertEqual([(p["battle_id"], p["drop_item"], p["drop_drm"],
                                   p["em_nummini"], p["em_nummax"]) for p in previews],
                                 [(1, 0.0, 1.0, 1, 1), (2, 1.0, 0.0, 1, 1)])
                first, last = battle["m_battle_sequence"]["battle_sequence"]
                escort, = first["slot_array"]
                guard, = last["slot_array"]
                self.assertEqual((guard["slot"], escort["slot"]), (0, 0))
                self.assertTrue(guard["boss"])
                self.assertFalse(escort["boss"])
                self.assertEqual([escort["param"][k] for k in ("em_hpnow", "em_atmax", "atk_num")], [35, 10, 1])
                char = escort["chara_id"]
                self.assertEqual(self.catalog[char]["collection_no"], number)
                material, = last["drop_array"]
                daruma, = first["drop_array"]
                self.assertEqual(material["slot"], guard["slot"])
                self.assertEqual(daruma, dict(type=2 if number == 4730 else 3, slot=0, val1=char, val2=1))
                result = self.clear(62004)
                self.assertEqual(result, self.clear(62004))
                self.assertEqual(result["first_flag"], [1])
                self.assertEqual(result["chara_array"][0]["char_id"], char)
                self.assertEqual(len(result["evo_item_array"]), 1)
                self.assertEqual(self.act("num_stock_chara")["num"], stage + 1)
                self.start_guard(args, expected=2502)
        remaining = self.start_guard(self.approach(16))
        self.assertEqual(remaining["m_area_param"]["battle_array"][0]["drop_drm"], 0)
        self.assertEqual(self.clear(62004)["chara_array"], [])

    def test_full_box_blocks_start_and_clear_without_losing_either_drop_or_step(self):
        args = self.approach(1)
        before = self.act("quest")["quest_player"]
        with database.activities.transaction(self.db) as tx:
            batch = gacha.GrantBatch(database.gacha.GachaTransaction(tx.definition_connection()), "7", self.catalog)
            for _ in range(99):
                batch.grant(41)
        self.start_guard(args, expected=2502)
        with database.activities.transaction(self.db) as tx:
            tx.put("7", "capacity", 1)
        battle = self.start_guard(args)
        with database.activities.transaction(self.db) as tx:
            gacha.GrantBatch(database.gacha.GachaTransaction(tx.definition_connection()), "7", self.catalog).grant(41)
        self.clear(62004, expected=400)
        self.assertEqual(self.act("evo_item_stock")["item_array"], [])
        self.assertEqual(self.act("quest")["quest_player"], before)
        self.assertEqual(self.start_guard(args), battle)
        with database.activities.transaction(self.db) as tx:
            tx.put("7", "capacity", 2)
        result = self.clear(62004)
        self.assertEqual(result, self.clear(62004))
        self.assertEqual(self.act("num_stock_chara")["num"], 102)
        self.assertEqual(self.act("evo_item_stock")["item_array"][0]["evo_item_num"], 1)
        unit, = result["chara_array"]
        self.act("equip", equip_tbl_id=0, tbl_id0_id0=unit["char_id"], tbl_id0_sn0=unit["serial_no"])
        self.assertEqual(self.act("quest")["quest_player"]["movable_flag_array"], [1])
