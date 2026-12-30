"""Formation changes across v63000 event start, return check and BP debit."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from tests import inventory_fixtures
from game import character_definitions, grace
from tests.test_board_events import BoardEventCase


class EventLineupTests(BoardEventCase):
    def test_two_sugoroku_players_can_borrow_each_other_and_complete_their_turns(self):
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)
        self._play_turns(borrow=True)

    def test_independent_sugoroku_players_can_complete_their_turns(self):
        self._play_turns(borrow=False)

    def _play_turns(self, borrow):
        players = ("7", "8")
        boards = {user: self.act("sugoroku", user) for user in players}

        def together(action):
            ready = Barrier(2, timeout=10)

            def run(user):
                ready.wait()
                return action(user)

            with ThreadPoolExecutor(2) as pool:
                return list(pool.map(run, players))

        def start(user):
            board = boards[user]
            return self.act("sugoroku_event_start", user, em_sugoroku_id=board["sugoroku_id"],
                            area_id=board["area_id"][0], cam_mode=True, help_user_id=(8 if user == "7" else 7) if borrow else -1)

        runs = together(start)
        keys = [run["m_battle_sequence"]["return_key"] for run in runs]
        self.assertNotEqual(*keys)
        together(lambda user: self.act("use_bp_sugoroku", user))
        for user, key in zip(players, keys):
            self.assertTrue(self.act("battle_return_check", user, return_key=key)["battle"])
        with patch("game.event_boards.secrets.randbelow", return_value=4):
            results = together(lambda user: self.clear(62003, user=user))
        for user, key, result in zip(players, keys, results):
            self.assertFalse(self.act("battle_return_check", user, return_key=key)["battle"])
            die, = self.act("sugoroku", user)["dice_no_table"]
            self.assertEqual(self.clear(62003, user=user), result)
            self.assertEqual(die, 5)
            self.assertEqual(self.act("sugoroku", user)["dice_no_table"], [die])

        def land(user):
            cell = boards[user]["map_param"][5]
            return self.act("sugoroku_user_update", user, sugoroku_id=1, pos_id=cell["pos_id"],
                            mass_id=cell["mass_id"], move_cnt=0, add_lap_num=0, friendStepItemIdList="[]")

        receipts = together(land)
        if borrow:
            def send(user, expected=0):
                cell = boards[user]["map_param"][5]
                return self.act("sugoroku_user_add_present", user, sugoroku_id=1, friend_id=8 if user == "7" else 7,
                                em_item_type=cell["effect_param1"], em_id=cell["effect_param2"],
                                em_num=cell["effect_param3"], em_level=cell["effect_param4"],
                                em_awake=cell["effect_param5"], expected=expected)

            together(send)
            self.assertEqual(together(land), receipts)
            for user in players:
                send(user, expected=2501)
                self.assertEqual(self.act("sugoroku", user)["sugoroku_present_num"], 1)
        for user in players:
            self.assertEqual(self.act("sugoroku", user)["sugoroku_player"]["pos_id"], 6)

    def test_sugoroku_reentry_uses_the_current_team_before_but_not_after_bp_debit(self):
        unit = character_definitions.stock_character(self.catalog, 5, db=self.db)
        unit.update(grace_num=1, grace=[grace.ability(1, 10, kind="xp")])
        inventory_fixtures.grant(self.db, "7", unit)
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
        inventory_fixtures.grant(self.db, "7", unit)
        args = dict(em_tough_enemy_id=1, em_difficulty=0, area_id=63001,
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
