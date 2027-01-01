"""Public signed routes and disposable MySQL. Use the supplied read-only map bundle."""

from dataclasses import replace
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path
from unittest.mock import patch

from tests import player_fixtures
from database import core
from database.activities import Activities
from game import battles, character_definitions, character_inventory, wallet
from tests.test_simulated_routes import SignedRequestCase


class BoardEventCase(SignedRequestCase):

    def setUp(self):
        super().setUp()
        self.db = replace(self.db, assets=Path("runtime").resolve())
        self.catalog = character_definitions.load(self.db)
        for user in ("7", "8"):
            character_inventory.acquire_starter(self.db, user, 0, 1, self.catalog)
            player_fixtures.mark_tutorial_complete(self.db, user)

    def act(self, name, user="7", **data):
        return self.post("request_" + name, user, **data)

    def bp(self):
        with core.transaction(self.db, Activities) as tx:
            return battles.spend(tx, "7")["bp"]

    def money(self, user="7"):
        return wallet.balance(self.db, user)["money"]

    def clear(self, area, **kwargs):
        return self.act("battle_clr", btlclr_json=json.dumps(dict(area_id=area)), b_survival=0,
                        b_sugoroku=int(area == 62003), sugoroku_id=int(area == 62003),
                        puzzle_mission_clear_num=0, medal_boost_rate=1.0, **kwargs)

    def start(self, mode):
        if mode == "sugoroku":
            area, = self.act(mode)["area_id"]
            options = dict(em_sugoroku_id=1)
            name = "sugoroku_event_start"
        else:
            area = self.act(mode)["areaId"]
            options = {}
            name = mode + "_start"
        return self.act(name, area_id=area, cam_mode=True, help_user_id=-1, **options)

    def quest_step(self, x, y, kind=0, **kwargs):
        player = self.act("quest")["quest_player"]
        return self.act("quest_user_update", quest_id=1, map_id=1, pos_id_x=x, pos_id_y=y,
                        old_pos_id_x=player["pos_id_x"], old_pos_id_y=player["pos_id_y"],
                        obj_type=kind, search_point_id_list="[1]", set_hp_rate=1.0,
                        friendStepItemIdList="[]", friendStepItemNumList="[]", **kwargs)

    def first_guard(self):
        self.quest_step(36, 99, 29, is_symbol_encount=True)
        return self.act("quest_event_start_symbol_encount", help_user_id=-1, cam_mode=True, em_quest_id=1,
                        map_id=1, pos_id_x=36, pos_id_y=99, obj_type=29)


class BoardEvents(BoardEventCase):
    def test_awakening_paid_win_real_unit_synthesis_and_reward_threshold(self):
        home = self.act("mypage")
        self.assertEqual((home["quest_id"], home["sugoroku_id"], home["insessionAwakeEvent"]), (1, 1, 1))
        shown = self.act("awake_event")
        self.assertEqual((shown["areaId"], shown["totalAwakeLv"], shown["nextPoint"]), (62001, 0, 1))
        self.act("use_bp_awake_event", expected=2011)
        before = self.bp()
        units = []
        for turn in (1, 2):
            seq = self.start("awake_event")
            self.assertEqual(seq, self.start("awake_event"))
            self.assertEqual(seq["areaParam"]["area_id"], 62001)
            self.assertEqual(self.bp(), before-turn+1)
            self.clear(62001, expected=400)
            self.act("use_bp_awake_event")
            self.act("use_bp_awake_event")
            self.assertEqual(self.bp(), before-turn)
            result = self.clear(62001)
            self.assertEqual(result["now_bp"], before-turn)
            unit, = result["chara_array"]
            self.assertEqual(unit["char_id"], 21)
            units.append(dict(char_id=21, serial_no=unit["serial_no"]))
            self.assertEqual(self.clear(62001), result)
        self.assertEqual(len(self.act("stock")["stock_array"]), 3)
        self.act("awake_event_reward")
        self.act("awake_synth", synth_json=json.dumps(dict(units[0], material=units[1:])))
        before = self.money()
        self.act("awake_event_reward")
        self.act("awake_event_reward")
        self.assertEqual(self.money(), before + 100)
        self.assertEqual(self.act("mypage")["insessionAwakeEvent"], 2)
        next_view = self.act("awake_event")
        self.assertEqual((next_view["totalAwakeLv"], next_view["nextPoint"]), (1, 1))

    def test_special_awake_uses_its_own_target_and_real_progress(self):
        view = self.act("awake_event_special")
        self.assertEqual(view["text00"], view["charaName"])
        self.assertEqual(view["text01"], "覚醒+1で100両")
        self.assertEqual(view["areaId"], 62002)
        self.start("awake_event_special")
        self.act("use_bp_awake_event")
        self.assertEqual(self.clear(62002)["chara_array"][0]["char_id"], 25)
        reward = self.act("awake_event_special_reward")
        self.assertEqual((reward["nowChara"]["name"], reward["awakeLv"]), (view["charaName"], 0))
        self.assertFalse(reward["next"])

    def test_retry_preserves_attempt_and_does_not_index_an_empty_mission_list(self):
        view = self.start("awake_event")
        self.act("use_bp_awake_event")
        before = self.bp()
        with core.transaction(self.db, Activities) as tx:
            run = tx.snapshot("7", "board.battle")
            run["response"]["battleSeq"]["puzzle_mission"] = []
            tx.store("7", "board.battle", run)
        self.assertEqual(self.start("awake_event"), view)
        self.assertEqual(self.bp(), before)
        key = view["battleSeq"]["return_key"]
        self.assertTrue(self.act("battle_return_check", return_key=key)["battle"])
        self.clear(62001)
        self.assertFalse(self.act("battle_return_check", return_key=key)["battle"])

    def test_sugoroku_pause_totals_match_the_clear_reward_on_the_last_enemy(self):
        waves = self.start("sugoroku")["m_battle_sequence"]["battle_sequence"]
        self.act("use_bp_sugoroku")
        result = self.clear(62003)
        enemies = [wave["slot_array"][0]["param"] for wave in waves]
        self.assertEqual([(p["em_money"], p["em_exp"]) for p in enemies],
                         [(0, 0), (result["get_money"], result["get_exp"])])

    def roll(self, face):
        faces = [face] if isinstance(face, int) else face
        with patch("game.event_boards.throw", return_value=faces):
            seq = self.start("sugoroku")
            self.assertEqual(len(seq["m_battle_sequence"]["battle_sequence"]), 2)
            self.assertEqual(len(seq["m_area_param"]["battle_array"]), 2)
            self.act("use_bp_sugoroku")
            self.act("use_bp_sugoroku")
            result = self.clear(62003)
            self.assertEqual(self.clear(62003), result)
        board = self.act("sugoroku")
        self.assertTrue(board["sugoroku_player"]["dice_throw_flag"])
        self.assertEqual(board["dice_no_table"], faces)
        return board

    def land(self, board, pos, lap=0, **kwargs):
        return self.act("sugoroku_user_update", sugoroku_id=1, pos_id=board["map_param"][pos-1]["pos_id"],
                        mass_id=board["map_param"][pos-1]["mass_id"], add_lap_num=lap,
                        move_cnt=0, friendStepItemIdList="[]", **kwargs)

    @patch("game.event_boards.draw_reward", lambda _: 40)
    def test_dice_requires_paid_win_and_exact_landing_before_reward(self):
        before = self.bp()
        self.act("use_bp_sugoroku", expected=2501)
        board = self.roll(2)
        self.assertEqual(self.bp(), before-1)
        money = self.money()
        self.land(board, 4, expected=2501)
        self.land(board, 3, 1, expected=2501)
        receipt = self.land(board, 3)
        self.assertEqual(self.land(board, 3), receipt)
        self.land(board, 3, 1, expected=2501)
        self.assertEqual(self.money(), money+20)
        self.assertFalse(self.act("sugoroku")["sugoroku_player"]["dice_throw_flag"])
        with core.transaction(self.db, Activities) as tx:
            tx.put("7", "sugoroku.pos", 44)
        board = self.roll(6)
        money = self.money()
        self.land(board, 3, expected=2501)
        self.assertTrue(self.land(board, 1, 1)["is_goal_reward"])
        self.assertEqual(self.money(), money)
        reward, = self.act("mail_list", page=1)["mailList"]
        self.assertEqual(self.act("mail_open", uid=reward["uid"])["money"], 100)
        self.assertEqual(self.act("mail_open", uid=reward["uid"])["money"], 0)
        self.assertEqual(self.money(), money+100)

    def test_dice_again_only_once_on_special_cell(self):
        self.act("sugoroku_dice_throw_again", sugoroku_id=1, expected=2501)
        self.roll(1)
        before = self.bp()
        with patch("game.event_boards.secrets.randbelow", return_value=2):
            dice = self.act("sugoroku_dice_throw_again", sugoroku_id=1)
        self.assertEqual(dice["dice_no_table"], [3])
        self.assertEqual(self.act("sugoroku_dice_throw_again", sugoroku_id=1), dice)
        board = self.act("sugoroku")
        self.assertEqual(board["sugoroku_player"]["pos_id"], 40)
        self.assertTrue(board["sugoroku_player"]["dice_throw_flag"])
        self.assertEqual(board["dice_no_table"], [3])
        self.assertEqual(self.bp(), before)
        self.land(board, 5)
        self.act("sugoroku_dice_throw_again", sugoroku_id=1, expected=2501)

    def test_bp_recovery_cells_restore_only_after_valid_landing(self):
        before = self.bp()
        board = self.roll(4)
        self.assertEqual(board["map_param"][4]["effect_id"], 8)
        self.assertEqual(board["map_param"][4]["effect_param1"], 1)
        self.land(board, 8, expected=2501)
        self.assertEqual(self.bp(), before-1)
        result = self.land(board, 5)
        self.assertEqual(self.bp(), before)
        self.assertEqual(self.land(board, 5), result)
        self.assertEqual(self.bp(), before)
        self.land(self.roll(1), 6)
        board = self.roll(2)
        self.assertEqual(board["map_param"][7]["effect_id"], 9)
        self.assertEqual(self.bp(), before-2)
        self.land(board, 8)
        self.assertEqual(self.bp(), before)

    def test_quest_map_steps_charge_key_door_and_reward(self):
        self.assertEqual(self.act("quest_init"), dict(map_id=1, is_outside_period=False))
        self.act("explorer_event_start", area_id=62004)
        self.act("explorer_event_start", area_id=2001, expected=400)
        self.assertTrue(self.act("quest_board", board_id=1)["text"])
        pos = self.act("quest")["quest_player"]
        self.assertEqual((pos["pos_id_x"], pos["pos_id_y"]), (36, 101))
        self.assertEqual(self.act("quest_user_move", quest_id=1, map_id=1, is_return=False)
                         ["remaining_step_num"], pos["remaining_step_num"]-1)
        self.quest_step(35, 99, expected=2502)
        self.quest_step(36, 100, 13)
        self.first_guard()
        self.clear(62004)
        result = self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=True,
                          obj_type=29, set_hp_rate=0.9)
        self.assertEqual(result["reward_param"], [dict(search_point=10, reward_name="20両")])
        self.assertEqual(self.act("quest_init")["map_id"], 1)
        self.assertEqual(self.act("quest")["quest_player"]["key_num_array"][0], 1)
        door = dict(quest_id=1, map_id=1, pos_id_x=35, pos_id_y=99, obj_type=8)
        self.quest_step(35, 99, 8, expected=2502)
        self.assertTrue(self.act("quest_open_door", **door)["is_open"])
        self.quest_step(35, 99)
        self.assertEqual(self.act("quest")["quest_player"]["key_num_array"][0], 0)
        money = self.money()
        milestone = self.quest_step(34, 99, 19)
        self.assertGreater(self.money(), money)
        self.assertEqual(milestone["reward_param"], [dict(search_point=20, reward_name="20両")])
        self.assertEqual(self.money(), money+20)
        reward, other = self.act("mail_list", page=1)["mailList"]
        self.assertNotEqual(reward["uid"], other["uid"])
        self.assertEqual(self.act("mail_open", uid=reward["uid"])["money"], 20)
        self.assertEqual(self.act("mail_open", uid=reward["uid"])["money"], 0)
        paid = self.money()
        self.assertEqual(paid, money+40)
        self.quest_step(35, 99)
        remaining = self.act("quest")["quest_player"]["remaining_step_num"]
        before = self.bp()
        self.assertEqual(self.act("quest_charge", quest_id=1)["base_step"], 5)
        self.assertEqual(self.bp(), before)
        self.act("use_bp_quest")
        self.assertEqual(self.bp(), before-1)
        self.assertEqual(self.act("quest")["quest_player"]["remaining_step_num"], remaining+5)
        self.quest_step(34, 99, 19, expected=2502)
        self.assertEqual(self.money(), paid)

    def test_quest_encounters_require_actual_movement_and_handle_win_and_loss(self):
        symbol = dict(map_id=1, pos_id_x=36, pos_id_y=99, obj_type=29)
        start = dict(help_user_id=-1, cam_mode=True, em_quest_id=1)
        self.act("quest_event_start_symbol_encount", **symbol, **start, expected=2502)
        self.act("quest_event_start", **start, ene_encount_table_id=1, expected=2502)
        self.quest_step(36, 100, 13)
        response = self.first_guard()
        self.assertEqual(response["m_area_param"]["area_id"], 62004)
        preview, = response["m_area_param"]["battle_array"]
        self.assertEqual((preview["target_id"], preview["drop_item"], preview["drop_drm"]), (21, 0.0, 1.0))
        wave, = response["m_battle_sequence"]["battle_sequence"]
        self.assertEqual(wave["drop_array"], [dict(type=3, slot=0, val1=8685, val2=1)])
        update = dict(quest_id=1, is_symbol_encount=True, obj_type=29, set_hp_rate=0.75)
        self.act("quest_user_update_for_result", **update, expected=2502)
        self.act("quest_user_update_symbol_encount", **symbol, quest_id=1, damage=10)
        self.act("quest_user_update_symbol_encount", **symbol, quest_id=1, damage=10)
        self.act("quest_user_update_for_lose", quest_id=1, expected=2502)
        self.act("quest_init")
        self.clear(62004, expected=400)
        self.assertEqual(self.act("evo_item_stock")["item_array"], [])
        self.assertEqual(self.act("num_stock_chara")["num"], 1)
        self.quest_step(36, 100)
        self.assertEqual(self.act("quest")["quest_player"]["key_num_array"][0], 1)
        retry = self.first_guard()
        hp = lambda battle: battle["m_battle_sequence"]["battle_sequence"][-1]["slot_array"][0]["param"]["em_hpnow"]
        self.assertEqual(hp(retry), hp(response)-10)
        result = self.clear(62004)
        self.assertEqual(result, self.clear(62004))
        self.assertEqual(result["stage_clr_bonus"], dict(type=3, icon_id=5, attribute=0, name="炎丸薬", num=1))
        self.assertEqual(result["evo_item_array"], [])
        self.assertEqual(result["chara_array"][0]["char_id"], 8685)
        item, = self.act("evo_item_stock")["item_array"]
        self.assertEqual((item["evo_item_id"], item["evo_item_num"]), (1001, 1))
        points = self.act("quest_user_update_for_result", **update)
        self.assertGreater(points["get_search_point"], 0)
        self.assertEqual(points, self.act("quest_user_update_for_result", **update))
        player = self.act("quest")["quest_player"]
        self.assertEqual(player["hp_rate"], 0.75)
        self.assertEqual(player["search_point"], points["search_point_total_before"]+points["get_search_point"])
        self.act("quest_event_start_symbol_encount", **symbol, **start, expected=2502)
        self.quest_step(36, 100)
        self.act("quest_event_start", **start, ene_encount_table_id=1)
        self.clear(62004)
        self.act("quest_user_update_for_result", quest_id=1, is_symbol_encount=False,
                 obj_type=0, set_hp_rate=0.6)
        self.act("quest_event_start", **start, ene_encount_table_id=1, expected=2502)

    def test_quest_normal_encounter_on_return_to_start(self):
        # A98, returning from (36, 102) triggers a normal battle on a start marker.
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)
        self.act("quest_init")
        self.act("quest", helper_id=8, help_chara_id=1, help_chara_awake=0)
        for old_y, y in ((101, 102), (102, 101)):
            self.act("quest_user_move", quest_id=1, map_id=1, is_return=False)
            self.act("quest_user_update", quest_id=1, map_id=1, old_pos_id_x=36, old_pos_id_y=old_y,
                     pos_id_x=36, pos_id_y=y, help_user_id=8, help_chara_id=1, help_chara_awake=0,
                     obj_type=-1, param1=0, search_point_id_list="[1]", set_hp_rate=1.0, is_warp=False,
                     is_symbol_encount=False, friendStepItemIdList="[]", friendStepItemNumList="[]")
        start = dict(help_user_id=8, cam_mode=True, em_quest_id=1, ene_encount_table_id=1)
        self.act("quest_event_start", **dict(start, ene_encount_table_id=2), expected=2502)
        battle = self.act("quest_event_start", **start)
        self.assertEqual(battle["m_area_param"]["area_id"], 62004)
        self.assertEqual(self.act("quest_event_start", **start), battle)
        self.act("quest_user_update_for_lose", quest_id=1)
        self.act("quest_event_start", **start, expected=2502)
        player = self.act("quest")["quest_player"]
        self.assertEqual((player["remaining_step_num"], player["search_point"]), (3, 2))

    def test_quest_returns_from_board_to_start_without_reporting_a_pickup(self):
        # Android 6.3.0, B98: the origin marker is not an interactive object.
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)
        self.act("quest_init")
        self.act("quest", helper_id=8, help_chara_id=1, help_chara_awake=0)
        common = dict(quest_id=1, map_id=1)
        update = dict(**common, old_pos_id_y=101, pos_id_y=101, set_hp_rate=1.0,
                      help_user_id=8, help_chara_id=1, help_chara_awake=0, is_symbol_encount=False, is_warp=False,
                      friendStepItemIdList="[]", friendStepItemNumList="[]", search_point_id_list="[1]")
        before = self.money()
        self.act("quest_user_move", **common, is_return=False)
        self.act("quest_board", board_id=1)
        self.act("quest_user_update", **update, old_pos_id_x=36, pos_id_x=35, obj_type=41, param1=1)
        self.act("quest_user_move", **common, is_return=False)
        back = dict(**update, old_pos_id_x=35, pos_id_x=36, obj_type=-1, param1=0)
        self.act("quest_user_update", **dict(back, param1=1), expected=2502)
        self.act("quest_user_update", **back)
        self.act("quest_user_update", **back)
        player = self.act("quest")["quest_player"]
        self.assertEqual((player["pos_id_x"], player["pos_id_y"], player["remaining_step_num"],
                          player["search_point"], self.money()), (36, 101, 3, 2, before))
        self.act("quest_user_move", **common, is_return=False)
        self.act("quest_user_update", **dict(back, old_pos_id_x=36, pos_id_y=100), expected=2502)

    def test_quest_chest_without_friend_can_be_opened_once_before_moving(self):
        before = self.money()
        board = self.act("quest")
        box, = [row for row in board["quest_map_obj"] if row["type"] == 1]
        # The sender's two windows print the map object's name verbatim.
        self.assertEqual((box["name"], box["param3"]), ("20両", 20))
        send = dict(quest_id=1, send_user_id=7, obj_uid=box["uid"], em_item_type=box["param1"],
                    em_id=box["param2"], em_num=box["param3"], em_level=box["param4"], em_awake=box["param5"])
        ready = Barrier(2, timeout=10)

        def open_box(_):
            ready.wait()
            return self.act("quest_user_add_present", **send)

        with ThreadPoolExecutor(max_workers=2) as pool:
            one, two = pool.map(open_box, range(2))
        self.assertCountEqual([one["is_not_add"], two["is_not_add"]], [False, True])
        self.assertEqual(one["quest_present"], two["quest_present"])
        item, = one["quest_present"]
        self.assertEqual(self.money(), before)
        self.assertEqual(self.act("quest")["quest_player"], board["quest_player"])
        self.quest_step(37, 101, 1)
        self.assertEqual(self.act("quest")["quest_player"]["remaining_step_num"], 4)
        self.act("quest_user_add_present", **send, expected=2502)
        self.act("quest_user_get_present", uid_list=json.dumps([item["uid"]]))
        self.assertEqual(self.money(), before+20)

    def test_friends_open_adjacent_chests_and_send_each_other_gifts_together(self):
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)
        for user in ("7", "8"):
            self.act("quest", user)
        ready = Barrier(2, timeout=10)

        def send(user):
            ready.wait()
            return self.act("quest_user_add_present", user, quest_id=1, obj_uid=6,
                            send_user_id=8 if user == "7" else 7, em_item_type=0,
                            em_id=0, em_num=20, em_level=0, em_awake=0)["is_not_add"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(send, ("7", "8"))), [False, False])
        for user in ("7", "8"):
            self.assertEqual(self.act("quest", user)["quest_present_num"], 1)

    def test_real_friend_present_requires_object_and_is_claimed_once(self):
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)
        self.act("quest", "8")
        friend, = self.act("quest")["quest_friend"]
        self.assertEqual(friend["user_id"], 8)
        before = self.money("8")
        send = dict(quest_id=1, send_user_id=8, em_item_type=0, em_id=0, em_num=20,
                    em_level=0, em_awake=0, obj_uid=6)
        self.act("quest_user_add_present", **dict(send, obj_uid=4), expected=2502)
        self.act("quest_user_add_present", **dict(send, em_num=999), expected=2502)
        self.assertFalse(self.act("quest_user_add_present", **send)["is_not_add"])
        self.assertTrue(self.act("quest_user_add_present", **send)["is_not_add"])
        mine = self.act("quest_user_add_present", **dict(send, send_user_id=7))
        self.assertEqual(mine["quest_present_num"], 1)
        self.assertIs(mine["quest_present"][0]["is_from_tresure_box"], True)
        self.quest_step(37, 101, 1)
        self.act("quest_user_add_present", **send, expected=2502)
        self.assertEqual(self.act("quest")["quest_present"], mine["quest_present"])
        item, = self.act("quest", "8")["quest_present"]
        self.assertIs(item["is_from_tresure_box"], False)
        self.assertEqual((item["name"], item["num"], item["isMoney"]), ("20両", 20, True))
        self.assertEqual(item["friend_name"], mine["quest_present"][0]["friend_name"])
        ids = json.dumps([item["uid"]])
        self.act("quest_user_get_present", uid_list=ids, expected=2502)
        self.act("quest_user_get_present", "8", uid_list=ids)
        self.act("quest_user_get_present", "8", uid_list=ids, expected=2502)
        self.assertEqual(self.money("8"), before+20)

    def test_quest_charge_spends_once_per_press_and_invalid_moves_never_pay(self):
        before = self.act("quest")["quest_player"]
        self.act("quest_user_move", expected=2502)
        self.act("quest_user_update", pos_id_x=36, pos_id_y=100, old_pos_id_x=36, old_pos_id_y=101,
                 obj_type=13, expected=2502)
        self.assertEqual(self.act("quest")["quest_player"], before)
        self.act("use_bp_quest", expected=2502)
        self.act("quest_charge", quest_id=1)
        available = self.bp()
        for left in reversed(range(available)):
            self.act("use_bp_quest")
            self.assertEqual(self.bp(), left)
        self.act("use_bp_quest", expected=2502)
        remaining = self.act("quest")["quest_player"]["remaining_step_num"]
        self.assertEqual(remaining, before["remaining_step_num"] + 5 * available)
        self.act("quest_charge", quest_id=1)
        self.act("use_bp_quest", expected=2502)
        self.assertEqual(self.act("quest")["quest_player"]["remaining_step_num"], remaining)
        self.act("quest_event_start", help_user_id=-1, cam_mode=True, em_quest_id=1,
                 ene_encount_table_id=1, expected=2502)
