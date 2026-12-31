"""Exercise v63000 mission starts, debits, rewards and retries on isolated MySQL."""
from game.player import usable_item_count
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from tests import player_fixtures
from database import core
from database.activities import Activities
from game import character_definitions, character_inventory, missions, server_clock, wallet
from tests import fixtures
from tests.mysql_instance import test_db
from tests.test_simulated_routes import SignedRequestCase


class ChallengeTests(SignedRequestCase):
    def setUp(self):
        self.db = test_db(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = (b"local-cipher", b"local-signature", 63000)
        self.catalog = character_definitions.load(self.db)
        character_inventory.acquire_starter(self.db, "1", 0, 1, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "1")

    def count(self, item):
        with core.transaction(self.db, Activities) as tx:
            return usable_item_count(tx, "1", item)

    def test_reciprocal_challenge_helpers_can_start_and_resume(self):
        self.simultaneous_starts((2, 1))

    def test_independent_challenges_can_start_and_resume(self):
        self.simultaneous_starts((-1, -1))

    def simultaneous_starts(self, helpers):
        character_inventory.acquire_starter(self.db, "2", 0, 1, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "2")
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)

        def both(action, **params):
            ready = Barrier(2, timeout=10)

            def send(user, helper):
                data = dict(params, help_user_id=helper) if action.endswith("_event_start") else params
                ready.wait()
                return self.post(action, user, **data)

            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(send, ("1", "2"), helpers))

        course, = self.post("request_survival")["survival_data"]
        for mode, params in (
            ("tough_enemy", dict(em_tough_enemy_id=1, em_difficulty=0, area_id=63001, attack_rate=1.0)),
            ("survival", dict(area_id=course["stage_data"][0], del_item=1, last_area=0)),
        ):
            with self.subTest(mode=mode):
                runs = both(f"request_{mode}_event_start", cam_mode=True, **params)
                keys = [run["m_battle_sequence"]["return_key"] for run in runs]
                self.assertNotEqual(*keys)
                if mode == "tough_enemy":
                    both("request_tough_enemy_useBp", useBp=1)
                else:
                    both("request_useStamina", area_id=-1, cam_mode=True, use_stamina=course["em_need_morale"])
                for user, key in zip(("1", "2"), keys):
                    self.assertTrue(self.post("request_battle_return_check", user, return_key=key)["battle"])
                if mode == "tough_enemy":
                    both("request_tough_enemy_user_update", tough_enemy_id=1, difficulty=0, damage=10_000,
                         medal_log10=2, medal_boost_rate=1)
                    with core.transaction(self.db, Activities) as tx:
                        self.assertEqual([usable_item_count(tx, user, 19) for user in ("1", "2")], [200, 200])
                else:
                    both("request_survival_area_clear", survival_id=1, difficulty=1, area_index=0,
                         reward_id=1, cam_mode=True)
                    results = both("request_battle_clr", btlclr_json=json.dumps(dict(area_id=params["area_id"])),
                                   b_survival=1, b_sugoroku=0)
                    self.assertEqual([r["survivla_get_item"][0]["m_num"] for r in results], [50, 50])
                for user, key in zip(("1", "2"), keys):
                    self.assertFalse(self.post("request_battle_return_check", user, return_key=key)["battle"])

    def test_abandoned_runs_expire_without_reward_or_losing_the_previous_damage(self):
        now = server_clock.unix_seconds()
        stage = dict(em_tough_enemy_id=1, em_difficulty=0, area_id=63001,
                     attack_rate=1.0, cam_mode=True, help_user_id=-1)
        damage = dict(tough_enemy_id=1, difficulty=0, damage=100, medal_log10=2, medal_boost_rate=1)
        survival = dict(area_id=63101, cam_mode=True, help_user_id=-1, del_item=1, last_area=0)
        with patch("game.server_clock.unix_seconds", return_value=now):
            self.post("request_tough_enemy_event_start", **stage)
            self.post("request_tough_enemy_useBp", useBp=1)
            self.post("request_tough_enemy_user_update", **damage)
            tough = self.post("request_tough_enemy_event_start", **stage)
            self.post("request_tough_enemy_useBp", useBp=1)
            first = self.post("request_survival_event_start", **survival)
        with patch("game.server_clock.unix_seconds", return_value=now+86399):
            self.assertEqual(self.post("request_survival_event_start", **survival), first)
            self.assertEqual(self.post("request_tough_enemy_event_start", **stage), tough)
        with patch("game.server_clock.unix_seconds", return_value=now+86400):
            self.post("request_tough_enemy_user_update", **dict(damage, damage=1000), expected=2500)
            self.post("request_survival_area_clear", survival_id=1, difficulty=1, area_index=0,
                      reward_id=1, cam_mode=True, expected=2012)
            for run in first, tough:
                key = run["m_battle_sequence"]["return_key"]
                self.assertFalse(self.post("request_battle_return_check", return_key=key)["battle"])
            self.assertEqual(self.count(19), 0)
            self.assertNotEqual(self.post("request_survival_event_start", **survival), first)
            next_run = self.post("request_tough_enemy_event_start", **stage)
            self.assertNotEqual(next_run, tough)
            self.assertEqual(next_run["m_user_data"]["m_course_data"][0]["m_now_hp"], 9900)

    def test_campaign_key_requires_inventory_and_expires_without_double_charge(self):
        stage_args = dict(cam_mode=True, adv_event_mode=False)
        view = self.post("request_mypage_stage", **stage_args)
        self.assertGreater(view["survival_info"]["cam_end_date"], server_clock.unix_seconds())
        stage, = [s for s in view["stage_array"] if s["stage_id"] == 632]
        self.assertEqual((stage["used_key_type"], stage["used_key_num"]), (1, 1))
        unlock = dict(val00=stage["stage_id"])
        self.assertEqual(self.post("request_unlock_keybattle", **unlock)["iResultNo"], 1)
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", 25, "銅ダルマの鍵", 1, 180)
        now = server_clock.unix_seconds()
        for _ in range(2):
            self.assertEqual(self.post("request_unlock_keybattle", **unlock)["iResultNo"], 0)
        self.assertEqual(self.count(25), 0)
        opened, = [s for s in self.post("request_mypage_stage", **stage_args)["stage_array"]
                   if s["stage_id"] == stage["stage_id"]]
        self.assertEqual(opened["used_key_num"], 0)
        area, = self.post("request_mypage_area", stage_id=stage["stage_id"], cam_mode=True)["area_array"]
        args = dict(cam_mode=True, area_id=area["area_id"])
        self.post("request_mypage_battle_start", **args)
        self.post("request_adv_part_data", adv_part_id=0, area_id=args["area_id"])
        self.post("request_battleSeq", **args, help_user_id=-1)
        self.post("request_useStamina", **args, use_stamina=-1)
        with patch("game.server_clock.unix_seconds", return_value=now+stage["minute_limit"]*60+2):
            result = self.post("request_battle_clr", btlclr_json=json.dumps(args), b_survival=0, b_sugoroku=0)
            self.assertTrue(result["chara_array"])
            self.post("request_battleSeq", **args, help_user_id=-1, expected=400)

    def test_campaign_captures_grant_one_free_draw_per_target_and_refresh_after_reentry(self):
        fixtures.seed_guide_pools(self.db, self.catalog, startup=True)
        now = server_clock.unix_seconds()
        for area, target, level, pick in ((2026, 142, 27, 142), (2056, 149, 47, 163), (2061, 156, 50, 156)):
            now += 86400
            with self.subTest(area=area), patch("game.server_clock.unix_seconds", return_value=now):
                with core.transaction(self.db, Activities) as tx:
                    tx.put("1", f"battle.clear.{area-1}", 1)
                args = dict(area_id=area, cam_mode=False)
                panel = dict(area_id=area, chara_id=target)
                self.assertTrue(self.post("request_mypage_battle_start", **args)["area_param"]["gacha_free"])
                info = self.post("request_battleSeq", **args, help_user_id=0)["boss_get_info"]
                self.assertEqual((info["boss_param"]["em_id"], info["lv"]), (target, level))
                self.assertTrue(info["boss_gacha_free"])
                self.post("request_useStamina", **args, use_stamina=-1)
                self.post("request_battle_clr", btlclr_json=json.dumps(args), b_survival=0, b_sugoroku=0)
                self.assertEqual(self.post("request_boss_get_gacha_param", **panel)["cost"], 0)
                before = self.post("request_num_stock_chara")["num"]
                self.post("request_boss_gacha", **panel, chara_lv=level+1, expected=400)
                with patch("game.gacha.random.choices", return_value=[pick]) as choose:
                    draw = self.post("request_boss_gacha", **panel, chara_lv=level)
                self.assertCountEqual(choose.call_args.args[0], [142, 149, 156, 163])
                self.assertEqual(choose.call_args.kwargs["weights"], [1, 1, 1, 1])
                self.assertEqual(draw["boss_get"], pick == target)
                unit = draw["get_chara"]
                self.assertEqual((unit["char_id"], unit["lv"]), (pick, level if pick == target else 1))
                self.post("request_boss_gacha", **panel, chara_lv=level, expected=400)
                stock = self.post("request_stock", session_id="next")["stock_array"]
                self.assertEqual(len(stock), before + 1)
                self.assertIn((pick, unit["serial_no"], unit["lv"], unit["exp"]),
                              [(u["char_id"], u["serial_no"], u["lv"], u["exp"]) for u in stock])
                self.assertFalse(self.post("request_mypage_battle_start", **args)["area_param"]["gacha_free"])

    def test_missed_boss_returns_to_the_same_captive_then_only_orders_can_retry(self):
        # B94: MyPageBossGet re-reads the offer immediately after a miss.
        fixtures.seed_guide_pools(self.db, self.catalog, startup=True)
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "battle.clear.2025", 1)
        args = dict(area_id=2026, cam_mode=False)
        offer = dict(area_id=2026, chara_id=142)
        target = dict(**offer, chara_lv=27)
        self.post("request_mypage_battle_start", **args)
        self.post("request_battleSeq", **args, help_user_id=0)
        self.post("request_useStamina", **args, use_stamina=-1)
        self.post("request_battle_clr", btlclr_json=json.dumps({"area_id": 2026}))
        count = self.post("request_num_stock_chara")["num"]
        self.assertEqual(self.post("request_boss_get_gacha_param", **offer)["cost"], 0)
        with patch("game.gacha.random.choices", side_effect=[[149], [156], [142]]) as choose:
            first = self.post("request_boss_gacha", **target)
            self.assertFalse(first["boss_get"])
            self.post("request_adv_part_chara_get", chara_id_list=[149])
            self.assertEqual(self.post("request_boss_get_gacha_param", **offer)["cost"], 120)
            self.post("request_boss_gacha", **target, expected=400)
            self.post("create_bill_boss_gacha", **dict(target, chara_lv=28), expected=400)
            self.post("create_bill_boss_gacha", **dict(target, area_id=2025), expected=400)
            receipt = self.post("create_bill_boss_gacha", **target)["id"]
            self.assertEqual(self.post("create_bill_boss_gacha", **target)["id"], receipt)
            second = self.post("apply_bill_boss_gacha", transaction_id=receipt)
            self.assertFalse(second["boss_get"])
            self.assertEqual(self.post("request_boss_get_gacha_param", **offer)["cost"], 120)
            next_receipt = self.post("create_bill_boss_gacha", **target)["id"]
            self.assertNotEqual(next_receipt, receipt)
            self.assertEqual(self.post("apply_bill_boss_gacha", transaction_id=receipt), second)
            third = self.post("apply_bill_boss_gacha", transaction_id=next_receipt)
            self.assertTrue(third["boss_get"])
            self.assertEqual(third["get_chara"]["lv"], 27)
            self.assertEqual(self.post("apply_bill_boss_gacha", transaction_id=next_receipt), third)
            self.post("request_boss_get_gacha_param", **offer, expected=400)
            self.post("create_bill_boss_gacha", **target, expected=400)
            self.assertEqual(choose.call_count, 3)
        self.assertEqual(self.post("request_num_stock_chara")["num"], count + 3)

    def test_persuasion_is_bound_to_the_paid_boss_and_consumes_one_item_and_one_attempt(self):
        fixtures.open_pool(self.db, "boss", [142])
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "battle.clear.2025", 1)
            player_fixtures.grant_item(tx, "1", 7, "説得アイテム（大）", 2, 52)
        args = dict(area_id=2026, cam_mode=False)
        seq = self.post("request_battleSeq", **args, help_user_id=-1)
        info = seq["boss_get_info"]
        self.assertTrue(info["get_flag"])
        self.assertEqual(info["boss_param"]["em_id"], 142)
        self.assertTrue(info["boss_gacha_free"])
        choice = dict(itemNo=7, charId=142, charLv=info["lv"])
        self.post("request_boss_get_persuasion", **choice, expected=400)
        self.post("request_useStamina", **args, use_stamina=-1)
        self.post("request_battle_clr", btlclr_json=json.dumps(args), b_survival=0, b_sugoroku=0)
        self.post("request_boss_get_gacha_param", chara_id=142, area_id=2026)
        self.post("request_boss_get_persuasion", **dict(choice, charId=149), expected=400)
        self.post("request_boss_get_persuasion", **dict(choice, charLv=99), expected=400)
        self.assertEqual(self.count(7), 2)
        before = self.post("request_num_stock_chara")["num"]
        self.assertTrue(self.post("request_boss_get_persuasion", **choice)["success"])
        self.post("request_boss_get_persuasion", **choice, expected=400)
        self.assertEqual(self.count(7), 1)
        self.assertEqual(self.post("request_num_stock_chara")["num"], before+1)

    def test_tough_victory_returns_the_paid_result_before_mission_report(self):
        row = self.post("request_tough_enemy")["tough_enemy_data"][0]
        ready = self.post("request_tough_enemy_ready", tough_enemy_id=1, difficulty=0, area_id=row["em_area_id"])
        route = "request_mission_update_battle_param"
        report = dict.fromkeys((key for key, _, _ in missions.GOALS), 5)
        report["defeat_enemy_array"] = []
        before = wallet.balance(self.db, "1")["money"]
        for damage in (100, 9900):
            start = self.post("request_tough_enemy_event_start", area_id=row["em_area_id"],
                              help_user_id=-1, cam_mode=True, attack_rate=ready["m_bpRates"][0]["m_atkRate"],
                              em_tough_enemy_id=1, em_difficulty=0)
            self.post("request_tough_enemy_useBp", useBp=1)
            clear = dict(btlclr_json=json.dumps(dict(area_id=start["m_area_param"]["area_id"])),
                         b_survival=0, b_sugoroku=0, sugoroku_id=0, puzzle_mission_clear_num=0, medal_boost_rate=1.0)
            self.post("request_battle_clr", **clear, expected=400)
            hit = dict(tough_enemy_id=1, difficulty=0, damage=damage, medal_log10=2, medal_boost_rate=1.0)
            self.post("request_tough_enemy_user_update", **hit)
            if damage == 100:
                self.post("request_battle_clr", **clear, expected=400)
                self.post(route, **report, http=409)
                self.assertEqual((self.count(19), wallet.balance(self.db, "1")["money"]), (0, before))
        self.assertEqual((self.count(19), wallet.balance(self.db, "1")["money"]), (200, before+50))
        self.post("request_battle_clr", **dict(clear, b_sugoroku=1), expected=400)
        self.post("request_battle_clr", **dict(clear, btlclr_json='{"area_id":63002}'), expected=400)
        result = self.post("request_battle_clr", **clear)
        self.assertEqual((result["clr_num"], result["get_money"], result["get_exp"]), (1, 50, 10))
        self.assertTrue(result["lv_param"])
        self.post(route, **report)
        self.post("request_tough_enemy_user_update", **hit)
        self.assertEqual(self.post("request_battle_clr", **clear), result)
        self.post(route, **dict(report, max_chain_num=6), http=409)
        self.assertEqual(self.post("request_mission")["m_user_data"][0]["em_mission_line"], 0)
        self.assertEqual((self.count(19), wallet.balance(self.db, "1")["money"]), (200, before+50))

    def test_tough_enemy_meter_is_fixed_at_start_damage_and_kill_are_not_replayable(self):
        top = self.post("request_tough_enemy")
        self.assertEqual(top["data_num"], 4)
        row = top["tough_enemy_data"][0]
        stage = dict(tough_enemy_id=top["tough_enemy_id"], difficulty=row["em_difficulty"])
        ready = self.post("request_tough_enemy_ready", **stage, area_id=row["em_area_id"])
        self.assertEqual(ready["m_toughEnemyInfo"]["m_hp"], 10_000)
        start = dict(area_id=row["em_area_id"], help_user_id=-1, cam_mode=True,
                     attack_rate=ready["m_bpRates"][1]["m_atkRate"],
                     em_tough_enemy_id=stage["tough_enemy_id"], em_difficulty=stage["difficulty"])
        self.post("request_tough_enemy_useBp", useBp=1, expected=2500)
        self.post("request_tough_enemy_event_start", **dict(start, attack_rate=99), expected=2500)
        seq = self.post("request_tough_enemy_event_start", **start)
        self.assertEqual(seq, self.post("request_tough_enemy_event_start", **start))
        slot, = seq["m_battle_sequence"]["battle_sequence"][0]["slot_array"]
        self.assertEqual(slot["param"]["model_id"], ready["m_toughEnemyInfo"]["m_modelID"])
        damage = dict(stage, damage=300, medal_log10=999, medal_boost_rate=999)
        self.post("request_tough_enemy_user_update", **damage, expected=2500)
        self.post("request_tough_enemy_useBp", useBp=1, expected=2500)
        self.post("request_tough_enemy_useBp", useBp=2)
        self.post("request_tough_enemy_useBp", useBp=2)
        self.post("request_tough_enemy_user_update", **damage)
        self.post("request_tough_enemy_user_update", **damage)
        self.assertEqual(self.count(19), 0)
        ready = self.post("request_tough_enemy_ready", **stage, area_id=row["em_area_id"])
        self.assertEqual(ready["m_toughEnemyInfo"]["m_hp"], 9700)
        character_inventory.acquire_starter(self.db, "2", 1, 5, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "2")
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        ally, = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        bonus = dict(myId=1, tgtId=ally["param"]["friend_id"], point=ally["point"], isFriend=True)
        self.post("request_tough_enemy_event_start", **dict(start, attack_rate=1.0, help_user_id=2))
        self.post("request_tough_enemy_useBp", useBp=1)
        self.post("request_support_bonus", **bonus, expected=400)
        for _ in range(2):
            self.post("request_tough_enemy_user_update", **dict(damage, damage=9999))
        self.assertEqual(self.count(19), 200)
        self.assertEqual(self.post("request_support_bonus", **bonus)["friend_p_add"], ally["point"])
        self.post("request_support_bonus", **bonus, expected=400)
        self.assertEqual(self.post("request_tough_enemy_ready", **stage,
                                   area_id=row["em_area_id"])["m_toughEnemyInfo"]["m_hp"], 10_000)

    def test_survival_requires_each_area_once_uses_one_stamina_debit_and_issues_key(self):
        with core.transaction(self.db, Activities, write=False) as tx:
            stamina, _, bp, *_ = tx.read("1")
        top = self.post("request_survival")
        row = top["survival_data"][0]
        self.assertEqual([(r["em_item_type"], r["em_id"], r["em_times"]) for r in row["reward_data"]],
                         [(3, 9, 0), (3, 9, 0), (3, 9, 0), (3, 25, 0), (3, 5, 0)])
        stage = dict(survival_id=top["survival_id"], difficulty=row["em_difficulty"])
        self.assertEqual(self.post("request_survival_stage")["em_stage_no"], row["stage_data"])
        self.assertEqual(self.post("request_survival_reward")["em_data"], row["reward_data"])
        args = dict(help_user_id=-1, cam_mode=True, del_item=0, last_area=1)
        self.post("request_survival_event_start", area_id=row["stage_data"][-1], **args, expected=2012)
        before = wallet.balance(self.db, "1")["money"]
        for index, area in enumerate(row["stage_data"]):
            args.update(area_id=area, del_item=int(index == 0), last_area=int(index == len(row["stage_data"])-1))
            seq = self.post("request_survival_event_start", **args)
            self.assertEqual(seq, self.post("request_survival_event_start", **args))
            key = dict(return_key=seq["m_battle_sequence"]["return_key"])
            self.assertTrue(self.post("request_battle_return_check", **key)["battle"])
            self.assertEqual(seq["m_area_param"]["area_id"], area)
            if not index:
                confirmation = dict(area_id=-1, cam_mode=True, use_stamina=row["em_need_morale"])
                self.post("request_useStamina", **confirmation)
                self.post("request_useStamina", **confirmation)
                self.post("request_useStamina", **dict(confirmation, use_stamina=0), expected=400)
                self.post("request_useStamina", **dict(confirmation, cam_mode=False), expected=400)
                self.post("request_useStamina", area_id=area, cam_mode=True, use_stamina=-1, expected=400)
            with core.transaction(self.db, Activities, write=False) as tx:
                current, _, current_bp, *_ = tx.read("1")
                self.assertEqual((current, current_bp), (stamina - 3, bp))
            claim = dict(stage, cam_mode=True, area_index=index, reward_id=row["em_reward_id"])
            self.post("request_survival_area_clear", **dict(claim, area_index=index+1), expected=2012)
            grant = self.post("request_survival_area_clear", **claim)
            self.assertEqual(grant, self.post("request_survival_area_clear", **claim))
            self.assertEqual(grant["m_get_reward"][0]["em_stage_num"], index+1)
        clear = dict(btlclr_json=json.dumps(dict(area_id=row["stage_data"][0])), b_survival=1, b_sugoroku=0)
        result = self.post("request_battle_clr", **clear)
        self.assertEqual(result, self.post("request_battle_clr", **clear))
        self.assertEqual([(item["m_item_type"], item["m_item_id"], item["m_area_reward"], item["m_num"])
                          for item in result["survivla_get_item"]],
                         [(item["em_item_type"], item["em_id"], item["em_stage_num"]-1, item["em_num"])
                          for item in row["reward_data"]])
        self.post("request_survival_user_update", **stage, times=999, stage_num=0, expected=2012)
        self.post("request_survival_user_update", **stage, times=1, stage_num=0)
        self.assertEqual(self.count(25), 1)
        bonus = dict(myId=1, tgtId=-1, point=0, isFriend=True)
        self.assertEqual(self.post("request_support_bonus", **bonus)["friend_p_add"], 0)
        self.post("request_support_bonus", **bonus, expected=400)
        self.assertEqual(wallet.balance(self.db, "1")["money"], before + sum(
            r["em_num"] for r in row["reward_data"] if r["em_id"] == 9))
        self.assertEqual(result["now_stamina"], 15-row["em_need_morale"])
        self.post("request_useStamina", **confirmation, expected=400)
        self.assertFalse(self.post("request_battle_return_check", **key)["battle"])
