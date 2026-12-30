"""Signed Android 6.3.0 first-play requests with the production route policy."""

from concurrent.futures import ThreadPoolExecutor
import tempfile

from tests import definition_fixtures, player_fixtures
from game import character_definitions
from game import tutorial_catalog
from tests import test_character_definitions, test_simulated_routes
from tests.mysql_instance import test_db


class StarterResumeTests(test_simulated_routes.SignedRequestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = test_db(tmp.name)
        self.config = (b"test-cipher", b"test-signature", 63000)
        self.catalog = character_definitions.load(self.db)
        self.tutorial_definitions = tutorial_catalog.load(self.db, self.catalog)

    def test_resume_at_first_battle_and_gift_for_each_starter(self):
        teams = ([1, 25, 29, 33, 37], [5, 21, 29, 33, 37], [9, 21, 25, 33, 37])
        for selection, expected in enumerate(teams):
            starter = expected[0]
            with self.subTest(selection=selection):
                user = str(50 + selection)
                session = "new"

                def action(name, **fields):
                    return self.post("request_" + name, user, session_id=session, **fields)

                action("update_mobaname")
                self.assertEqual(action("title_param", vc="63000")["br"], 0)
                action("savedata_create", character_id=selection, inviteCode="")
                action("init_savedata")
                initial = action("battle_compo", help=0, discovery=0, big_boss=False)["equip_array"]
                self.assertEqual([c["char_id"] for c in initial], expected)
                self.assertEqual({c["param"]["em_attribute"] for c in initial}, set(range(5)))
                first = action("new_tutorial", cam_mode=False)
                self.assertEqual(first["friendChara"]["char_id"], starter)
                session = "resume"
                self.assertEqual(action("title_param", vc="63000")["br"], 2)
                action("init_savedata")
                battle = action("new_tutorial", cam_mode=False)
                self.assertEqual(battle["battleSeq"]["return_key"], first["battleSeq"]["return_key"])
                self.assertEqual(action("mypage")["user_status"]["chara_id"], selection)
                team = action("battle_compo", help=0, discovery=0, big_boss=False)["equip_array"]
                self.assertEqual(team, initial)
                action("set_adv_part_play_flag", adv_part_id=1, event_type=1)
                action("useStamina", area_id=1, cam_mode=False, use_stamina=-1)
                action("battle_clr", **FirstPlayTests.result)
                action("set_adv_part_play_flag", adv_part_id=1, event_type=2)
                session = "gift"
                self.assertEqual(action("tutorial_progress"), {"progress": 8, "new_tutorial": True})
                self.assertEqual(action("title_param", vc="63000")["br"], 2)
                action("tutorial_clear")
                action("tutorial_clear")
                self.assertEqual(action("title_param", vc="63000")["br"], 1)
                status = action("mypage")["user_status"]
                self.assertEqual((status["chara_id"], status["tutorial_step"], status["new_tutorial"]),
                                 (starter, 9, False))
                scroll, = action("user_item")["user_items"]
                self.assertEqual((scroll["item_id"], scroll["num"]), (22, 1))
                other = (selection + 1) % 3
                replay = action("tutorial_init_chara_id", select_chara_no=other)
                self.assertEqual(replay["firstTeamList"], list(range(5)))
                self.assertEqual([c["char_id"] for c in replay["stockCharaList"]], teams[other])
                self.assertEqual([c["char_id"] for c in action("stock")["stock_array"]], [starter])
                normal = action("battle_compo", help=0, discovery=0, big_boss=False)["equip_array"]
                self.assertEqual([c["char_id"] for c in normal], [starter, -1, -1, -1, -1, -1])


def connected_groups(board):
    """Orthogonal matches on the 6×5 wire board, without diagonal or edge wrapping."""
    remaining = {(x, y) for x in range(6) for y in range(5)}
    groups = []
    while remaining:
        x, y = remaining.pop()
        color = board[y][x]
        cells = [(x, y)]
        for x, y in cells:
            for point in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if point in remaining and board[point[1]][point[0]] == color:
                    remaining.remove(point)
                    cells.append(point)
        if len(cells) >= 4:
            groups.append((color, cells))
    return groups


class FirstPlayTests(test_simulated_routes.SignedRequestCase):
    def setUp(self):
        super().setUp()
        self.tutorial_definitions = tutorial_catalog.parse(
            test_character_definitions.tutorial_rows(), self.catalog)

    def test_replay_fills_five_slots_before_the_client_appends_the_helper(self):
        test_character_definitions.add_tutorial_soldiers(self.catalog)
        stock = self.post("request_stock")
        for selection, character in enumerate((41, 73, 89)):
            replay = self.post("request_tutorial_init_chara_id", select_chara_no=selection)
            self.assertEqual(replay["firstTeamList"], [0, 1, 2, 3, 4])
            team = replay["stockCharaList"]
            self.assertEqual([c["char_id"] for c in team], [character, 25, 29, 33, 37])
            self.assertTrue(all(c["serial_no"] == 0 for c in team[1:]))
            self.assertGreater(team[0]["param"]["model_id"], 0)
        self.post("request_tutorial_init_chara_id", select_chara_no=True, http=400)
        self.assertEqual(self.post("request_stock"), stock)
        self.assertEqual(self.post("request_new_tutorial", cam_mode=False)["chara_id"], 0)

    def test_enemy_levels_and_preview_are_independent_of_the_friend_level(self):
        definition_fixtures.save_rules(self.db, "character_initial_values",
                                        dict(initial_level=2, initial_experience=100))
        battle = self.post("request_new_tutorial", cam_mode=False)
        self.assertEqual(battle["friendChara"]["lv"], 2)
        waves = battle["battleSeq"]["battle_sequence"]
        previews = battle["areaParam"]["battle_array"]
        self.assertEqual((len(waves), len(previews)), (4, 4))
        for number, (wave, preview) in enumerate(zip(waves, previews), 1):
            slot, = wave["slot_array"]
            self.assertEqual((preview["area_id"], preview["battle_id"], preview["target_id"]),
                             (1, number, slot["chara_id"]))
            self.assertEqual((slot["lv"], preview["em_lv"]), (1, 1))
            self.assertEqual(slot["param"]["em_race"], 1)
            self.assertEqual(wave["drop_array"], [])
        self.assertEqual(self.post("request_new_tutorial", session_id="resume", cam_mode=False), battle)

    def test_first_play_script_matches_the_selected_color_and_changes_board_for_recovery(self):
        for selection, user, starter in ((0, "1", 41), (1, "2", 73), (2, "guest", 89)):
            battle = self.post("request_new_tutorial", user, cam_mode=False)
            self.assertEqual((battle["chara_id"], battle["friendChara"]["char_id"]), (selection, starter))
            sequence = battle["battleSeq"]
            # GetStartMassType and FallInit both swap the selected color with zero.
            colors = list(range(6))
            colors[0], colors[selection] = selection, 0
            board = [[colors[i] for i in row["block_x"]] for row in sequence["block_y"]]
            self.check_guided_moves(board, colors)
            waves = sequence["battle_sequence"]
            # The scripted cross must leave a live target for free play.
            self.assertEqual(len(waves), 4)
            self.assertEqual([w["bg_change"] for w in battle["areaParam"]["battle_array"]], [0, 0, 1, 0])
            final = waves[3]["slot_array"][0]["param"]
            self.assertGreater(final["em_hpmini"], 2 * 1572)
            self.assertEqual(final["em_hpnow"], final["em_hpmax"])
            self.assertEqual(final["em_attribute"], (selection + 1) % 3)
            self.assertEqual(waves[2]["slot_array"][0]["param"]["em_attribute"], 3)
            self.assertEqual(waves[3]["slot_array"][0]["em_startcnt"], 1)

    def check_guided_moves(self, board, colors):
        # GamePuzzle.FallInit visits the original deleted positions in row-major order.
        refill = iter(colors[i] for i in (0, 4, 2, 4, 5, 3, 0, 4, 2, 2, 0, 1, 4, 3, 1, 4, 2, 2, 1, 3, 1, 4, 0))
        self.assertEqual(connected_groups(board), [])
        moves = (
            (4, 3, -3, 0, []), (1, 3, 0, -3, []), (1, 0, 3, 0, [0]),
            (4, 1, 0, 1, [0, 3]), (5, 1, 0, 1, [0, 4]),
        )
        for turn, (x, y, dx, dy, expected) in enumerate(moves, 1):
            if dx:
                board[y] = board[y][-dx:] + board[y][:-dx]
            else:
                column = [row[x] for row in board]
                for index, value in enumerate(column):
                    board[(index + dy) % 5][x] = value
            groups = connected_groups(board)
            self.assertCountEqual([color for color, _ in groups], [colors[i] for i in expected])
            for _, cells in groups:
                self.assertEqual(len(cells), 4)
                # A straight four would attack the entire enemy formation.
                self.assertTrue(all(len(set(axis)) > 1 for axis in zip(*cells)))
            incoming = [[] for _ in range(6)]
            for cy, cx in sorted((cy, cx) for _, cells in groups for cx, cy in cells):
                incoming[cx].append(next(refill))
                board[cy][cx] = None
            for cx in range(6):
                survivors = [row[cx] for row in board if row[cx] is not None]
                for row, value in zip(board, incoming[cx] + survivors, strict=True):
                    row[cx] = value
            self.assertEqual(connected_groups(board), [])
            if turn == 4:
                before_light_enemy = ("042530", "431404", "342204", "535443", "521510")
                self.assertEqual(board, [[colors[int(v)] for v in row] for row in before_light_enemy])

    def test_replay_after_clear_can_load_the_battle_with_no_new_save(self):
        test_character_definitions.add_tutorial_soldiers(self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "1")
        before = self.post("request_stock")
        preview = self.post("request_tutorial_init_chara_id", select_chara_no=2)
        self.assertEqual(preview["stockCharaList"][0]["char_id"], 89)
        battle = self.post("request_new_tutorial", cam_mode=False)
        self.assertEqual(battle["friendChara"]["char_id"], 41)
        self.post("request_useStamina", area_id=1, cam_mode=False, use_stamina=-1)
        self.assertEqual(self.post("request_battle_clr", **self.result)["now_stamina"], 20)
        self.assertEqual(self.post("request_stock"), before)
        self.assertEqual(self.post("request_tutorial_progress")["progress"], 9)

    def test_tutorial_item_is_the_black_scroll_shown_by_the_gift_window(self):
        item = self.post("request_item_param", itm_id=22)["item_param"]
        self.assertEqual((item["name"], item["icon_id"], item["use_item_id"]), ("黒の巻物", 65, 22))
        self.assertEqual(self.post("request_user_item")["user_items"], [])

    def test_formation_checkpoint_survives_resume_without_accepting_a_skip(self):
        progress = "request_tutorial_progress"
        update = "request_tutorial_progress_update"
        self.assertEqual(self.post(progress), {"progress": 0, "new_tutorial": True})
        for _ in range(2):
            self.assertIsNone(self.post(update, progress=1))
        for invalid in (True, 0, 2, 8, 9, 10):
            self.post(update, progress=invalid, http=400)
        self.post(update, "missing", progress=1, http=409)
        self.assertEqual(self.post(progress, session_id="resumed"), {"progress": 1, "new_tutorial": True})
        self.assertEqual(self.post("request_mypage")["user_status"]["tutorial_step"], 1)
        self.assertEqual(self.post(progress, "2")["progress"], 0)

    result = dict(btlclr_json='{"area_id":1,"get_money":9999}', b_survival=2, b_sugoroku=0,
                  sugoroku_id=0, puzzle_mission_clear_num=0, medal_boost_rate=1.0)

    def test_new_tutorial_settles_as_mode_two_and_resumes_at_gift(self):
        self.post("request_battle_clr", **self.result, expected=400)
        self.post("request_set_adv_part_play_flag", adv_part_id=6, event_type=1)
        battle = self.post("request_new_tutorial", cam_mode=False)
        self.assertEqual(battle["battleSeq"]["battle_sequence"][0]["slot_array"][0]["param"]["em_race"], 1)
        key = dict(return_key=battle["battleSeq"]["return_key"])
        self.assertTrue(self.post("request_battle_return_check", **key)["battle"])
        self.assertFalse(self.post("request_battle_return_check", "2", **key)["battle"])
        self.post("request_battle_clr", **dict(self.result, btlclr_json='{"area_id":2}'), expected=400)
        self.post("request_battle_clr", **dict(self.result, b_survival=0), expected=400)
        before = self.post("request_update_money")
        for _ in range(2):
            self.post("request_useStamina", area_id=1, cam_mode=False, use_stamina=-1)
        for _ in range(2):
            result = self.post("request_battle_clr", **self.result)
            self.assertEqual((result["get_money"], result["get_exp"], result["clr_num"]), (0, 0, 1))
            self.assertEqual((result["now_stamina"], result["now_bp"]), (20, 3))
        self.assertFalse(self.post("request_battle_return_check", **key)["battle"])
        self.assertEqual(self.post("request_tutorial_progress")["progress"], 8)
        self.assertEqual(self.post("request_update_money"), before)
        self.assertEqual(self.post("request_user_item")["user_items"], [])

    def test_resume_can_supply_missing_end_and_retry_after_item_limit(self):
        self.post("request_new_tutorial", cam_mode=False)
        self.post("request_set_adv_part_play_flag", adv_part_id=6, event_type=1)
        self.post("request_battle_clr", **self.result)
        self.post("request_tutorial_clear", http=409)
        # A restart may enter FirstPlayDirector again before the gift window.
        self.post("request_new_tutorial", cam_mode=False, session_id="resume")
        self.post("request_useStamina", area_id=1, cam_mode=False, use_stamina=-1, session_id="resume")
        retried = self.post("request_battle_clr", **self.result, session_id="resume")
        self.assertEqual((retried["now_stamina"], retried["clr_num"]), (20, 1))
        self.post("request_adv_part_data", adv_part_id=6, area_id=-1, session_id="resume")
        self.post("request_set_adv_part_play_flag", adv_part_id=6, event_type=2, session_id="resume")
        player_fixtures.put_item(self.db, "1", 22, 2**31 - 1, 22, "黒の巻物", "", 1, 65)
        self.post("request_tutorial_clear", http=409)
        self.assertEqual(self.post("request_tutorial_progress")["progress"], 8)
        player_fixtures.set_item_quantity(self.db, "1", 22, 2)
        self.post("request_tutorial_clear")
        scroll, = self.post("request_user_item")["user_items"]
        self.assertEqual((scroll["item_id"], scroll["num"]), (22, 3))

    def test_clear_requires_the_first_battle_and_grants_one_scroll_across_retries(self):
        clear = "request_tutorial_clear"
        play = "request_set_adv_part_play_flag"
        self.post(clear, http=409)
        self.post("request_new_tutorial", cam_mode=False)
        self.post(play, adv_part_id=6, event_type=1)
        self.post(clear, http=409)
        self.post("request_battle_clr", **self.result)
        self.post(play, adv_part_id=6, event_type=2)
        with ThreadPoolExecutor(2) as executor:
            responses = list(executor.map(lambda _: self.post(clear), range(2)))
        self.assertEqual(responses, [None, None])
        self.assertEqual(self.post("request_tutorial_progress"), {"progress": 9, "new_tutorial": False})
        self.assertEqual(self.post("request_mypage")["user_status"]["tutorial_step"], 9)
        self.assertEqual(self.post("request_adv_part_data", adv_part_id=101, area_id=101)["advPartId"], 101)
        self.post("request_new_tutorial", cam_mode=False)
        self.post("request_battle_clr", **self.result)
        self.post(clear)
        scroll, = self.post("request_user_item")["user_items"]
        self.assertEqual((scroll["item_id"], scroll["num"]), (22, 1))
        self.assertEqual(self.post("request_user_item", "2")["user_items"], [])
