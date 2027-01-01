"""Exploration skills on the active formation, with original map grids and signed actions."""

from database.activities import Activities
from unittest.mock import patch

from tests import inventory_fixtures
from database import core
from game import character_definitions
from tools.character_data.character_sources import research_data
from tools.restore_characters import skill_name
from tests.test_board_events import BoardEventCase


class QuestAbilities(BoardEventCase):
    def place(self, map_id, x, y, hp=1.0):
        with core.transaction(self.db, Activities) as tx:
            tx.put("7", "quest.current_map", map_id)
            tx.store("7", f"quest.1.{map_id}.hp_rate", hp)
            for name, value in (("pos_id_x", x), ("pos_id_y", y)):
                tx.put("7", f"quest.1.{map_id}." + name, value)

    def walk(self, x, y, expected=0):
        quest = self.act("quest")
        player = quest["quest_player"]
        self.act("quest_user_update", quest_id=1, map_id=quest["map_id"], pos_id_x=x, pos_id_y=y,
                 old_pos_id_x=player["pos_id_x"], old_pos_id_y=player["pos_id_y"], obj_type=-1,
                 param1=0, set_hp_rate=1.0, search_point_id_list="[1]", expected=expected)
        return self.act("quest")["quest_player"]

    def unit(self, number):
        unit, = (row for row in self.catalog.values() if row["collection_no"] == number)
        return unit

    def equip(self, number, level=0):
        unit = self.unit(number)
        char = character_definitions.stock_character(self.catalog, unit["id"], db=self.db)
        char["awake_param"]["lv"] = level
        inventory_fixtures.grant(self.db, "7", char)
        self.act("equip", equip_tbl_id=0, tbl_id0_id0=unit["id"], tbl_id0_sn0=0)

    def test_explorers_use_reviewed_models_and_independent_skill_slots(self):
        for number in (4730, 4836, 4838, 4839, 5071, 5384, 5553, 5554, 5649, 5704, 5918, 5919, 5920,
                       5924, 6771, 6772):
            with self.subTest(number=number):
                unit = self.unit(number)
                row = research_data.quest[str(number)]
                self.assertEqual(unit["model_id"], research_data.supplement["quests"][str(number)])
                self.assertEqual((unit["name"], unit["star_level"]), (row["name"], row["stars"]))
                for field, skill in zip(("em_cnat", "em_cnat2", "em_cnat3", "em_cnat4"),
                                        (row["skill"], *row["awake"]), strict=True):
                    self.assertEqual(unit["param"][field]["em_cnatname"], skill_name(skill))

    def test_changing_team_invalidates_real_walk_plus_quote(self):
        self.equip(5649)
        self.assertEqual(self.act("quest_charge", quest_id=1)["bonus_step"], 4)
        self.act("equip", equip_tbl_id=0, tbl_id0_id0=1, tbl_id0_sn0=0)
        self.act("use_bp_quest", expected=2502)
        self.assertEqual(self.act("quest_charge", quest_id=1)["bonus_step"], 0)

    def test_water_move_crosses_water_only_while_the_bearer_is_equipped(self):
        self.place(3, 103, 108)
        self.assertEqual(self.walk(103, 109, expected=2502)["remaining_step_num"], 5)
        self.equip(5918)
        quest = self.act("quest")
        flags = quest["quest_player"]["movable_flag_array"]
        self.assertEqual(flags, [1])
        self.assertEqual({m["mass_type"] for m in quest["quest_map_mass"] if m["move_flag"] in flags},
                         {12, 13})
        self.assertEqual(self.walk(103, 109)["pos_id_y"], 109)
        self.assertEqual(self.walk(102, 109, expected=2502)["remaining_step_num"], 4)
        self.act("equip", equip_tbl_id=0, tbl_id0_id0=1, tbl_id0_sn0=0)
        self.assertEqual(self.walk(104, 109, expected=2502)["movable_flag_array"], [])
        self.assertEqual(self.walk(103, 110)["remaining_step_num"], 3)

    def test_poison_floor_uses_server_hp_and_never_kills_the_party(self):
        self.place(2, 32, 88, hp=0.065)
        self.assertEqual(self.walk(31, 88)["hp_rate"], 0.015)
        self.assertEqual(self.walk(30, 88)["hp_rate"], 0.01)
        self.assertEqual(self.walk(31, 88)["hp_rate"], 0.01)

    def test_poison_resistance_does_not_ward_off_magma(self):
        self.place(2, 32, 88)
        self.equip(5071)
        after = self.walk(31, 88)
        self.assertEqual(after["damage_reduce_rate_array"], [60, 0])
        self.assertEqual(after["hp_rate"], 0.98)
        self.assertEqual(after["search_point"], 2)
        self.place(4, 117, 35)
        first = self.walk(117, 34)
        self.assertEqual((first["hp_rate"], first["search_point"]), (0.9, 2))
        self.equip(4839)
        after = self.walk(116, 34)
        self.assertEqual(after["damage_reduce_rate_array"], [0, 100])
        self.assertEqual((after["hp_rate"], after["search_point"]), (0.9, 3))

    def gate(self, map_id):
        with core.transaction(self.db, Activities) as tx:
            tx.put("7", "quest.current_map", map_id)
        quest = self.act("quest")
        symbol, = [o for o in quest["quest_map_obj"] if o["type"] == 29+(map_id-1)%5]
        door, = [o for o in quest["quest_map_obj"] if 8 <= o["type"] <= 12]
        self.place(map_id, symbol["pos_id_x"], symbol["pos_id_y"])
        # Isolate the door decision after the guard was defeated.
        with core.transaction(self.db, Activities) as tx:
            tx.put("7", f'quest.1.{map_id}.used.{symbol["uid"]}', 1)
        return dict(quest_id=1, map_id=map_id, obj_type=door["type"],
                    pos_id_x=door["pos_id_x"], pos_id_y=door["pos_id_y"])

    def give_key(self, gate):
        with core.transaction(self.db, Activities) as tx:
            tx.put("7", f'quest.1.{gate["map_id"]}.key.{gate["obj_type"]-8}', 1)

    def test_unlock_needs_a_key_matches_door_color_and_cannot_be_rerolled(self):
        self.equip(5384)
        gate = self.gate(1)
        with patch("secrets.randbelow", return_value=0) as roll:
            self.assertFalse(self.act("quest_open_door", **gate)["is_open"])
            roll.assert_not_called()
            self.give_key(gate)
            result = self.act("quest_open_door", **gate)
            self.assertEqual(result, dict(is_open=True, is_unlock_skill=True,
                                          unlock_skill_chara_name="花屋・細川ガラシャ",
                                          unlock_skill_name="アンロック・ブロンズLV3"))
            self.assertEqual(self.act("quest_open_door", **gate), result)
            roll.assert_called_once_with(100)
        self.assertEqual(self.act("quest")["quest_player"]["key_num_array"][0], 1)
        self.act("quest_open_door", **gate, expected=2502)
        silver = self.gate(2)
        self.give_key(silver)
        with patch("secrets.randbelow", return_value=0):
            self.assertFalse(self.act("quest_open_door", **silver)["is_unlock_skill"])
        self.assertEqual(self.act("quest")["quest_player"]["key_num_array"][1], 0)

    def test_awakened_silver_unlock_covers_bronze_and_silver_and_can_miss(self):
        self.equip(5924, level=10)
        for map_id, attempt, success in ((1, 0, True), (2, 0, True), (3, 0, False), (6, 99, False)):
            with self.subTest(map_id=map_id):
                gate = self.gate(map_id)
                self.give_key(gate)
                with patch("secrets.randbelow", return_value=attempt):
                    result = self.act("quest_open_door", **gate)
                self.assertTrue(result["is_open"])
                self.assertEqual(result["is_unlock_skill"], success)
                self.assertEqual(result["unlock_skill_name"], "アンロック・シルバーLV3" if success else "")
                self.assertEqual(sum(self.act("quest")["quest_player"]["key_num_array"]), int(success))

    def test_gold_unlock_can_keep_a_rainbow_key(self):
        self.equip(5704, level=40)
        gate = self.gate(5)
        self.give_key(gate)
        with patch("secrets.randbelow", return_value=0):
            result = self.act("quest_open_door", **gate)
        self.assertEqual(result["unlock_skill_name"], "アンロック・ゴールドLV5")
        self.assertEqual(self.act("quest")["quest_player"]["key_num_array"][4], 1)

    def test_encounter_rate_supports_both_directions_and_stronger_close_effect(self):
        for number, level, rate in ((6771, 0, 70), (6772, 0, 60), (4730, 30, 110)):
            self.equip(number, level)
            self.assertEqual(self.act("quest")["quest_player"]["encount_adjust_rate"], rate)
