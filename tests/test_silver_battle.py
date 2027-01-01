"""Use silver keys from the board through the v63000 signed routes."""
from database.activities import Activities
from concurrent.futures import ThreadPoolExecutor
import json
from unittest.mock import patch

from database import core
from database.campaigns import ordinary
from game import commander_state, numeric_rules, server_clock
from game.domain.experience import ExperienceCurve
from tests.fixtures import publish_campaign
from tests import test_board_events, test_board_keys


class SilverBattleTests(test_board_events.BoardEventCase):
    roll = test_board_events.BoardEvents.roll
    land = test_board_events.BoardEvents.land
    milestone = test_board_keys.BoardKeys.milestone
    items = test_board_keys.BoardKeys.items

    def stage(self, stage_id=633):
        stages = self.act("mypage_stage", cam_mode=True, adv_event_mode=False)["stage_array"]
        self.assertEqual(stages[0]["mode_grace"], 1)
        self.assertEqual(stages[1]["stage_id"], 632)
        self.assertIn(stages[2]["stage_id"], range(640, 647))
        self.assertEqual(stages[-1]["stage_id"], 651)
        self.assertIn(stage_id, [s["stage_id"] for s in stages])
        return next(s for s in stages if s["stage_id"] == stage_id)

    def unlock(self, stage=633):
        return self.act("unlock_keybattle", val00=stage)["iResultNo"]

    def reserve_stamina(self):
        # One extra bar from a commander level increase, like B06.
        with core.transaction(self.db, Activities) as tx:
            xp = ExperienceCurve(**numeric_rules.load_commander_progression(tx)["experience_formula"]).threshold(11)
            commander_state.edit_progress(tx, "7", dict(experience=str(xp), stamina=40, bp=tx.read("7")[2]),
                                          {"experience", "stamina"})

    @patch("game.event_boards.draw_reward", lambda _: 40)
    def test_fifth_lap_mail_opens_hunt_and_paid_run_survives_timeout(self):
        now = server_clock.unix_seconds()
        with patch("game.server_clock.unix_seconds") as clock:
            for turn in range(15):
                clock.return_value = now + (turn + 1) * 3600
                faces, target = (([6, 5, 5], 17), ([6, 5, 5], 33), ([6, 6, 5], 1))[turn % 3]
                result = self.land(self.roll(faces), target, int(target == 1))
            self.assertIn("銀ダルマの鍵", result["goal_reward_name"])
            silver = self.stage()
            self.assertEqual((silver["stage_name"], silver["used_key_type"], silver["used_key_num"],
                              silver["minute_limit"]), ("たぬき狩り", 2, 1, 60))
            self.assertEqual(self.unlock(), 1)
            self.act("mail_all_open")
            self.assertEqual(self.items(), {25: 1, 26: 1})
            self.assertEqual(self.unlock(), 0)
            self.assertEqual(self.items().get(26, 0), 0)
            self.assertEqual(self.items()[25], 1)
            opened = self.stage()
            self.assertEqual((opened["used_key_type"], opened["used_key_num"], opened["cam_end_date"]),
                             (0, 0, clock.return_value + 3600))
            areas = self.act("mypage_area", stage_id=633, cam_mode=True)["area_array"]
            self.assertEqual([(a["area_id"], a["area_consumption"], a["num_battle"]) for a in areas],
                             [(63301, 25, 5), (63302, 35, 5)])
            args = dict(cam_mode=True, area_id=63302)
            self.act("adv_part_data", adv_part_id=0, area_id=63302)
            self.act("mypage_battle_start", cam_mode=False, area_id=63302, expected=400)
            with patch("game.normal_battles.secrets.randbelow", side_effect=[0, 40, 62, 92, 99]):
                preview = self.act("mypage_battle_start", **args)["area_param"]
            self.assertEqual([w["target_id"] for w in preview["battle_array"]], [425, 426, 788, 789, 790])
            self.assertEqual(self.act("mypage_battle_start", **args)["area_param"], preview)
            self.act("battleSeq", **args, help_user_id=-1, expected=400)
            self.reserve_stamina()
            with patch("game.battle_drops.secrets.randbelow", return_value=0):
                seq = self.act("battleSeq", **args, help_user_id=-1)
            slots = [w["slot_array"][0] for w in seq["battle_sequence"]]
            self.assertEqual([s["chara_id"] for s in slots], [425, 426, 788, 789, 790])
            self.assertTrue(all(s["param"]["em_hpmini"] <= 100000 for s in slots[:-1]))
            self.assertEqual(slots[-1]["param"]["em_hpmini"], 720000)
            self.assertEqual([d["type"] for w in seq["battle_sequence"] for d in w["drop_array"]], [2, 3, 2, 3, 3])
            self.clear(63302, expected=400)
            self.act("useStamina", **args, use_stamina=25, http=400)
            # SignedRequestCase writes both user_id fields for useStamina.
            # Only battleSeq sends help_user_id=-1 for solo Super.
            debit = dict(**args, use_stamina=-1)
            self.act("useStamina", **debit)
            self.assertEqual(self.act("mypage")["user_status"]["stamina"], 5)
            clock.return_value = opened["cam_end_date"]
            self.assertTrue(self.act("battle_return_check", return_key=seq["return_key"])["battle"])
            recovered = self.act("mypage")["user_status"]["stamina"]
            self.act("useStamina", **debit)
            self.act("useStamina", **args, use_stamina=35)
            self.assertEqual(self.act("mypage")["user_status"]["stamina"], recovered)
            self.assertEqual(self.act("battleSeq", **args, help_user_id=-1), seq)
            result = self.clear(63302)
            self.assertEqual([u["char_id"] for u in result["chara_array"]], [425, 426, 788, 789, 790])
            self.assertEqual((result["get_money"], result["get_exp"]), (24500, 4900))
            # NetworkManager.retryNetRequest can replay the same BattleClr
            # after the key expires. The paid receipt must not grant again.
            status = self.act("mypage")["user_status"]
            stock = self.act("stock")["stock_array"]
            self.assertEqual(self.clear(63302), result)
            refreshed = self.act("mypage")["user_status"]
            for field in ("ryo", "exp", "stamina"):
                self.assertEqual(refreshed[field], status[field])
            self.assertEqual(self.act("stock")["stock_array"], stock)
            self.act("battleSeq", **args, help_user_id=-1, expected=400)
            self.assertEqual(self.stage()["clr_flag"], 0)
            bronze = result["chara_array"][2]
            body = dict(char_id=1, serial_no=0, material=[dict(char_id=788, serial_no=bronze["serial_no"])])
            awake = self.act("awake_synth", synth_json=json.dumps(body))
            self.assertEqual(awake["new_param"]["awake_param"]["lv"], 1)

    def test_awakening_materials_are_registered_without_running_the_fc2_importer(self):
        page = self.act("mypage_chara")
        self.assertEqual(page["awakeRaccoonDog"],
                         [dict(chara_id=key, rarity=stars) for key, stars in enumerate(range(4, 8), 788)])
        for key, book in ((425, 208), (426, 209), (788, 739), (789, 740), (790, 741), (791, 742)):
            param = self.catalog[key]["param"]
            self.assertEqual((param["model_id"], param["book_no"]), (key, book))
            self.assertEqual(param["em_cnat"]["em_cnatname"], "商売の達人LV1" if key < 788 else "武者修行LV1")
            self.assertEqual(param["em_spat"]["em_spatname"], "なし")
            self.assertEqual(self.act("chara_status", em_id=key)["em_spat"], param["em_spat"])

    def test_game_over_reads_single_revival_offer_first_without_granting_or_consuming(self):
        self.milestone(5)
        self.act("mail_all_open")
        self.reserve_stamina()
        self.assertEqual(self.unlock(), 0)
        args = dict(area_id=63302, cam_mode=True)
        self.act("battleSeq", **args, help_user_id=-1)
        catalog = self.act("shop_item", item_id=-1)["shop_items"]
        self.act("useStamina", **args, use_stamina=-1)
        before = self.money(), self.items()
        for _ in range(2):
            rows = self.act("shop_item", item_id=-1)["shop_items"]
            self.assertEqual(rows, catalog)
            self.assertEqual((rows[0]["sale_item_id"], rows[0]["use_item_id"], rows[0]["price"]), (5, 1, 0))
        self.assertEqual(self.act("shop_item", "8", item_id=-1)["shop_items"], catalog)
        self.assertEqual(self.act("mypage")["shop_items"], catalog)
        self.post("create_bill_item", "7", sale_id=0, quantity=1, sub_id=-1, expected=400)
        self.assertEqual((self.money(), self.items()), before)
        self.clear(63302)
        self.assertEqual(self.act("shop_item", item_id=-1)["shop_items"], catalog)

    def test_low_tier_debits_25_and_next_paid_run_can_roll_new_enemies(self):
        self.milestone(5)
        self.act("mail_all_open")
        self.reserve_stamina()
        self.assertEqual(self.unlock(), 0)
        args = dict(area_id=63301, cam_mode=True)
        with patch("game.normal_battles.secrets.randbelow", return_value=99):
            start = self.act("battleSeq", **args, help_user_id=-1)
        self.assertEqual([w["slot_array"][0]["chara_id"] for w in start["battle_sequence"]], [789] * 5)
        self.act("useStamina", **args, use_stamina=25)
        self.act("useStamina", **args, use_stamina=25)
        self.assertEqual(self.act("mypage")["user_status"]["stamina"], 15)
        self.assertEqual(self.clear(63301)["chara_array"], [])
        with patch("game.normal_battles.secrets.randbelow", return_value=0):
            next_area = self.act("mypage_battle_start", **args)["area_param"]
        self.assertEqual([wave["target_id"] for wave in next_area["battle_array"]], [425] * 5)

    def test_unlocks_are_atomic_and_separate_from_copper_and_gold(self):
        self.milestone(2)
        self.milestone(40)
        self.act("mail_all_open")
        self.assertEqual(self.unlock(), 1)
        self.assertEqual(self.items(), {25: 1, 27: 1})
        self.assertEqual(self.unlock(632), 0)
        self.assertEqual(self.stage()["used_key_type"], 2)
        self.act("mypage_area", stage_id=633, cam_mode=True, expected=400)
        self.act("adv_part_data", adv_part_id=0, area_id=63301, http=404)
        self.act("battleSeq", area_id=63301, cam_mode=True, help_user_id=-1, expected=400)
        self.milestone(5)
        with patch("game.server_clock.unix_seconds", return_value=server_clock.unix_seconds() + 3600):
            self.milestone(20)
        self.act("mail_all_open")
        self.assertEqual(self.items()[26], 2)
        for invalid in ("633", 633.0, True, 63301):
            self.assertEqual(self.unlock(invalid), 1)
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(self.unlock, [633, 633])), [0, 0])
        end = self.stage()["cam_end_date"]
        with patch("game.server_clock.unix_seconds", return_value=end - 1):
            self.assertEqual(self.unlock(), 0)
            self.assertEqual(self.stage()["cam_end_date"], end)
        self.assertEqual(self.items()[26], 1)
        self.assertEqual(self.items()[27], 1)
        self.assertEqual(self.stage(651)["used_key_type"], 3)
        self.act("mypage_area", "8", stage_id=633, cam_mode=True, expected=400)

    def test_expired_unpaid_sequence_cannot_be_restored_by_another_key(self):
        self.milestone(5)
        self.milestone(20)
        self.act("mail_all_open")
        self.assertEqual(self.unlock(), 0)
        self.reserve_stamina()
        args = dict(area_id=63301, cam_mode=True)
        seq = self.act("battleSeq", **args, help_user_id=-1)
        key = dict(return_key=seq["return_key"])
        self.assertTrue(self.act("battle_return_check", **key)["battle"])
        with patch("game.server_clock.unix_seconds", return_value=self.stage()["cam_end_date"]):
            self.assertFalse(self.act("battle_return_check", **key)["battle"])
            self.act("useStamina", **args, use_stamina=-1, expected=400)
            self.assertEqual(self.unlock(), 0)
            self.assertEqual(self.items().get(26, 0), 0)
            self.assertFalse(self.act("battle_return_check", **key)["battle"])
            self.act("useStamina", **args, use_stamina=-1, expected=400)
            self.assertNotEqual(self.act("battleSeq", **args, help_user_id=-1)["return_key"], key["return_key"])

    def test_custom_campaign_cannot_shadow_silver_area(self):
        first = ordinary(self.db)[0]
        for area in (63301, 63302):
            publish_campaign(self.db, [dict(first, area_id=area)])
            self.act("mypage_stage", cam_mode=False, adv_event_mode=False, expected=400)
