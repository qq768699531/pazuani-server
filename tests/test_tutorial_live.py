"""Signed Android 6.3.0 first-play requests with the production route policy."""

from concurrent.futures import ThreadPoolExecutor

import database.player
from game import tutorial_catalog
from tests import test_character_definitions, test_simulated_routes


class FirstPlayTests(test_simulated_routes.SignedRequestCase):
    def setUp(self):
        super().setUp()
        self.tutorial_definitions = tutorial_catalog.parse(
            test_character_definitions.tutorial_rows(), self.catalog)

    def test_replay_inserts_the_preview_at_slot_zero_without_changing_starter(self):
        stock = self.post("request_stock")
        for selection, character in enumerate((41, 73, 89)):
            replay = self.post("request_tutorial_init_chara_id", select_chara_no=selection)
            self.assertEqual(replay["firstTeamList"], [0])
            self.assertEqual([c["char_id"] for c in replay["stockCharaList"]], [character])
        self.post("request_tutorial_init_chara_id", select_chara_no=True, http=400)
        self.assertEqual(self.post("request_stock"), stock)
        self.assertEqual(self.post("request_new_tutorial", cam_mode=False)["chara_id"], 41)

    def test_replay_after_clear_can_load_the_battle_with_no_new_save(self):
        database.player.mark_tutorial_complete(self.db, "1")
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
        database.player.put_item(self.db, "1", 22, 2**31 - 1, 22, "黒の巻物", "", 1, 65)
        self.post("request_tutorial_clear", http=409)
        self.assertEqual(self.post("request_tutorial_progress")["progress"], 8)
        database.player.set_item_quantity(self.db, "1", 22, 2)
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
