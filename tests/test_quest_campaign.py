"""v63000 bundled map progression through signed requests and disposable MySQL."""

from collections import deque
from unittest.mock import patch

from tools import skill_presets
from game import server_clock
from resources import quest_map_assets
from tests import test_board_events


def _pos(row):
    return row["pos_id_x"], row["pos_id_y"]


def _walk(grid, blocked, start, goal, *, avoid=None):
    todo = deque([(start, [])])
    seen = {start}
    while todo:
        (x, y), path = todo.popleft()
        if (x, y) == goal:
            return path
        for nx, ny in ((x+1, y), (x-1, y), (x, y+1), (x, y-1)):
            if (nx, ny) != avoid and (nx, ny) not in seen and (1 <= nx <= grid.width and 1 <= ny <= grid.height
                    and grid.at(nx-1, ny-1) not in blocked):
                todo.append(((nx, ny), path + [(nx, ny)]))
                seen.add((nx, ny))
    if avoid is None:
        raise AssertionError(f"unreachable {start} -> {goal}")


class QuestCampaign(test_board_events.BoardEventCase):
    def test_quest_result_accepts_the_single_solo_support_callback_after_victory(self):
        self.quest_step(36, 100, 13)
        self.first_guard()
        bonus = dict(myId=7, tgtId=-1, isFriend=True, point=0)
        self.act("support_bonus", **bonus, expected=400)
        result = self.clear(62004)
        self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=True, obj_type=29, set_hp_rate=1.0)
        self.assertEqual(self.act("support_bonus", **bonus)["friend_p_add"], 0)
        self.assertEqual(self.clear(62004), result)
        self.act("support_bonus", **bonus, expected=400)

    def test_base_encounters_and_active_party_abilities(self):
        self.assertEqual(self.act("quest")["quest_player"]["encount_adjust_rate"], 100)
        with patch.dict(self.catalog[1]["param"], em_cnat=skill_presets.skill_preset(112)):
            self.assertEqual(self.act("quest")["quest_player"]["encount_adjust_rate"], 90)
        self.quest_step(36, 100, 13)
        self.first_guard()
        self.clear(62004)
        self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=True, obj_type=29, set_hp_rate=0.85)
        with patch.dict(self.catalog[1]["param"], em_cnat=skill_presets.skill_preset(113)):
            self.assertEqual(self.act("quest")["quest_player"]["auto_recover_rate"], 10)
            self.quest_step(36, 100)
            self.assertEqual(self.act("quest")["quest_player"]["hp_rate"], 0.95)
            self.quest_step(36, 99)
            self.assertEqual(self.act("quest")["quest_player"]["hp_rate"], 1)

    def test_charge_uses_active_walk_bonus_and_requires_matching_quote(self):
        bp = self.bp()
        with patch.dict(self.catalog[1]["param"], em_cnat=skill_presets.skill_preset(108)):
            quote = self.act("quest_charge", quest_id=1)
            self.assertEqual((quote["base_step"], quote["bonus_step"]), (5, 1))
        self.act("use_bp_quest", expected=2502)
        self.assertEqual(self.bp(), bp)
        with patch.dict(self.catalog[1]["param"], em_cnat=skill_presets.skill_preset(108)):
            self.act("quest_charge", quest_id=1)
            self.act("use_bp_quest")
            self.act("use_bp_quest")
        self.assertEqual(self.bp(), bp-2)
        self.assertEqual(self.act("quest")["quest_player"]["remaining_step_num"], 17)

    def test_single_window_checks_projected_steps_before_each_payment(self):
        from database import core
        from database.activities import Activities
        with core.transaction(self.db, Activities) as tx:
            tx.put("7", "quest.1.1.remaining_step_num", 89)
        self.assertEqual(self.act("quest")["quest_player"]["remaining_step_num"], 89)
        self.act("quest_charge", quest_id=1)
        self.act("use_bp_quest")
        self.act("use_bp_quest")
        self.act("use_bp_quest", expected=2502)
        self.assertEqual(self.bp(), 1)
        self.assertEqual(self.act("quest")["quest_player"]["remaining_step_num"], 99)

    def test_leaving_charge_to_walk_requires_reopening_before_next_payment(self):
        self.act("quest")
        self.act("quest_charge", quest_id=1)
        self.act("use_bp_quest")
        self.act("quest_user_update", quest_id=1, map_id=1, old_pos_id_x=36, old_pos_id_y=101,
                 pos_id_x=36, pos_id_y=100, obj_type=13, param1=1, set_hp_rate=1.0,
                 search_point_id_list="[1,5]")
        self.act("use_bp_quest", expected=2502)
        self.act("quest_charge", quest_id=1)
        self.act("use_bp_quest")
        self.assertEqual(self.bp(), 1)
        self.assertEqual(self.act("quest")["quest_player"]["remaining_step_num"], 14)

    def test_all_fifty_maps_reached_in_order_with_matching_keys_doors_and_symbols(self):
        now = server_clock.unix_seconds()
        stages = set()
        for n in range(1, 51):
            with self.subTest(map_id=n), patch("game.server_clock.unix_seconds", return_value=now+n*86400):
                self.assertEqual(self.act("quest_init")["map_id"], n)
                param = self.act("quest")
                grid = quest_map_assets.load_map(n, self.db.assets)
                blocked = {m["mass_type"] for m in param["quest_map_mass"] if m["move_flag"]}
                objects = {o["type"]: o for o in param["quest_map_obj"]}
                color = (n-1) % 5
                player = param["quest_player"]
                here, left = _pos(player), player["remaining_step_num"]
                self.assertEqual(param["map_id"], n)
                self.assertTrue(all(obj["map_id"] == n for obj in objects.values()))
                self.assertEqual(len({_pos(obj) for obj in objects.values()}), len(objects))
                board = self.act("quest_board", board_id=objects[41]["param1"])["text"]
                self.assertIn("所持0", board)
                self.assertIn("再入場" if n < 50 else "踏破", board)
                for obj in objects.values():
                    _walk(grid, blocked, here, _pos(obj))
                stages.add(here)
                route = [_pos(objects[kind]) for kind in (13+color, 29+color, 8+color, 19)]
                self.assertEqual(_walk(grid, blocked, here, route[-1]), route)
                # Even a unit able to cross water cannot bypass a required tile.
                walls = blocked - {12, 13}
                for tile in route[:-1]:
                    self.assertIsNone(_walk(grid, walls, route[-1], here, avoid=tile))
                for kind in (13+color, 29+color, 8+color, 19):
                    dest = _pos(objects[kind])
                    for x, y in _walk(grid, blocked, here, dest):
                        if not left:
                            left += self.act("quest_charge", quest_id=1)["base_step"]
                            self.act("use_bp_quest")
                        slot = kind if (x, y) == dest else 0
                        cell = dict(map_id=n, pos_id_x=x, pos_id_y=y, obj_type=slot)
                        if slot == 8+color:
                            self.assertTrue(self.act("quest_open_door", quest_id=1, **cell)["is_open"])
                        self.act("quest_user_update", quest_id=1, old_pos_id_x=here[0], old_pos_id_y=here[1],
                                 is_symbol_encount=slot==29+color, search_point_id_list="[1]", set_hp_rate=1.0,
                                 friendStepItemIdList="[]", friendStepItemNumList="[]", **cell)
                        here, left = (x, y), left-1
                    if kind == 29+color:
                        battle = self.act("quest_event_start_symbol_encount", help_user_id=-1, cam_mode=True,
                                          em_quest_id=1, **cell)
                        wave, = battle["m_battle_sequence"]["battle_sequence"]
                        guard, = wave["slot_array"]
                        self.assertEqual((guard["slot"], guard["boss"]), (0, True))
                        # 6.3.0 GameCockpit.EnemyLoad -> Utility.GetLCharaFilePath adds one.
                        model = guard["param"]["model_id"] + 1
                        self.assertEqual(model, self.catalog[guard["chara_id"]]["model_id"])
                        portrait = self.db.assets / "resource/UI/img_character/texture_char" / f"No_{model}.assetbundle"
                        self.assertTrue(portrait.is_file(), portrait)
                        self.clear(62004)
                        self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=True,
                                 obj_type=29+color, set_hp_rate=0.75)
                        self.assertEqual(self.act("quest_init")["map_id"], n)
                        player = self.act("quest")["quest_player"]
                        self.assertEqual(_pos(player), here)
                        self.assertEqual(player["key_num_array"][color], 1)
                        self.assertEqual(player["remaining_step_num"], left)
                    if kind == 8+color:
                        self.assertEqual(self.act("quest_init")["map_id"], n)
                        self.assertEqual(self.act("quest")["quest_player"]["key_num_array"][color], 0)
                self.assertEqual(self.act("quest")["quest_player"]["remaining_step_num"], left)
            if n < 50 and self.act("quest_init")["map_id"] != n+1:
                self.fail(f"unable to leave map {n}")
        self.assertEqual(self.act("quest_init")["map_id"], 50)
        self.assertEqual(len(stages), 50)

    def _battle_at_gate(self):
        self.quest_step(36, 100, 13)
        self.assertEqual(self.act("quest_init")["map_id"], 1)
        self.first_guard()
        self.assertEqual(self.act("quest_init")["map_id"], 1)
        self.clear(62004)

    def _finish_at_gate(self):
        self.assertEqual(self.act("quest_init")["map_id"], 1)
        self.assertEqual(self.act("quest")["quest_player"]["key_num_array"][0], 1)
        door = self.act("quest_open_door", quest_id=1, map_id=1, pos_id_x=35, pos_id_y=99, obj_type=8)
        self.assertTrue(door["is_open"])
        self.quest_step(35, 99)
        self.assertEqual(self.act("quest_init")["map_id"], 1)
        self.quest_step(34, 99, 19)

    def test_disconnect_after_clear_can_advance_without_losing_or_repeating_rewards(self):
        self._battle_at_gate()
        self._finish_at_gate()
        self.assertEqual(self.act("quest_init")["map_id"], 2)
        before = self.act("quest")["quest_player"]
        late = dict(quest_id=1, is_symbol_encount=True, obj_type=29, set_hp_rate=0.45)
        result = self.act("quest_user_update_for_result", **late)
        self.assertEqual(result, self.act("quest_user_update_for_result", **late))
        self.assertEqual(self.act("quest")["quest_player"], before)
        self.assertEqual(self.act("evo_item_stock")["item_array"][0]["evo_item_num"], 1)

    def test_advancement_requires_door_symbol_victory_and_reward(self):
        self._battle_at_gate()
        self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=True, obj_type=29, set_hp_rate=0.8)
        self._finish_at_gate()
        self.assertEqual(self.act("quest")["map_id"], 1)
        self.assertEqual(self.act("quest_init")["map_id"], 2)
        self.assertEqual(self.act("quest_init")["map_id"], 2)
        self.assertEqual(self.act("quest_init", "8")["map_id"], 1)
        self.act("quest_user_move", quest_id=1, map_id=1, is_return=False, expected=2502)
        second = self.act("quest")
        self.assertEqual(second["map_id"], 2)
        self.assertEqual(second["quest_player"]["remaining_step_num"], 6)
        self.assertEqual(second["quest_player"]["key_num_array"], [0] * 5)
        self.assertEqual(second["quest_player"]["search_point"], 0)
        for axis in "xy":
            self.assertEqual(second["quest_player"]["pos_id_"+axis], second["start_pos_id_"+axis])
