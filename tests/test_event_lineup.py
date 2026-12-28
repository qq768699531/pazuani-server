"""Formation changes across v63000 event start, return check and BP debit."""
from game import character_definitions, character_inventory, grace
from tests.test_board_events import BoardEventCase


class EventLineupTests(BoardEventCase):
    def test_sugoroku_reentry_uses_the_current_team_before_but_not_after_bp_debit(self):
        unit = character_definitions.stock_character(self.catalog, 5, db=self.db)
        unit.update(grace_num=1, grace=[grace.ability(1, 10, kind="xp")])
        character_inventory.grant(self.db, "7", unit)
        before = self.bp()
        original = self.start("sugoroku")["m_battle_sequence"]["return_key"]
        self.act("equip", equip_tbl_id=0, tbl_id0_id0=5, tbl_id0_sn0=0)
        self.assertFalse(self.act("battle_return_check", return_key=original)["battle"])
        self.act("use_bp_sugoroku", expected=2501)
        self.assertEqual(self.bp(), before)
        seq = self.start("sugoroku")
        current = seq["m_battle_sequence"]["return_key"]
        self.assertNotEqual(current, original)
        self.assertEqual(self.start("sugoroku"), seq)
        self.act("use_bp_sugoroku")
        self.act("equip", equip_tbl_id=0, tbl_id0_id0=1, tbl_id0_sn0=0)
        self.assertTrue(self.act("battle_return_check", return_key=current)["battle"])
        self.assertEqual(self.start("sugoroku"), seq)
        self.act("use_bp_sugoroku")
        self.assertEqual(self.bp(), before - 1)
        self.assertEqual(self.clear(62003)["get_exp"], 11)

    def test_tough_enemy_can_be_reselected_after_an_unpaid_formation_change(self):
        unit = character_definitions.stock_character(self.catalog, 5, db=self.db)
        character_inventory.grant(self.db, "7", unit)
        args = dict(em_tough_enemy_id=1, em_difficulty=1, area_id=63001,
                    attack_rate=1.0, cam_mode=True, help_user_id=-1)
        first = self.act("tough_enemy_event_start", **args)["m_battle_sequence"]["return_key"]
        self.act("equip", equip_tbl_id=0, tbl_id0_id0=5, tbl_id0_sn0=0)
        self.assertFalse(self.act("battle_return_check", return_key=first)["battle"])
        self.act("tough_enemy_useBp", useBp=1, expected=2500)
        before = self.bp()
        second = self.act("tough_enemy_event_start", **args)["m_battle_sequence"]["return_key"]
        self.assertNotEqual(first, second)
        self.act("tough_enemy_useBp", useBp=1)
        self.act("equip", equip_tbl_id=0, tbl_id0_id0=1, tbl_id0_sn0=0)
        self.assertTrue(self.act("battle_return_check", return_key=second)["battle"])
        self.act("tough_enemy_useBp", useBp=1)
        self.assertEqual(self.bp(), before - 1)
