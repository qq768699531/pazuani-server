"""Signed ordinary battles with explicit server-owned drops."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

import database.activities
import database.gacha
import database.player
from game import gacha, wallet
from admin import campaigns
from tests import fixtures
from tests.test_simulated_routes import SignedRequestCase


class BattleDropTests(SignedRequestCase):
    start = dict(cam_mode=False, area_id=17)
    clear = dict(btlclr_json='{"area_id":17,"chara_array":[{"char_id":89}]}',
                 b_survival=0, b_sugoroku=0, sugoroku_id=0, puzzle_mission_clear_num=0,
                 medal_boost_rate=1.0)

    def setUp(self):
        super().setUp()
        self.placeholder_defaults = False
        database.player.mark_tutorial_complete(self.db, "1")

    def configure(self, drops):
        row = dict(stage_id=12, stage_name="Stage", adv_part_id=0, area_id=17, area_name="First",
                   requires=[], area_consumption=4, money=93, exp=21, bg_id=3, bgm_id=1,
                   boss_bgm_id=2, game_time=60, enemies=[dict(chara_id=73, lv=2), dict(chara_id=89, lv=5)],
                   drops=drops)
        (self.db.runtime / "battle_v63000.json").write_text(json.dumps([row]), encoding="utf-8")

    def test_party_drop_abilities_affect_preview_and_server_rolls_by_kind(self):
        self.configure([dict(wave=1, slot=0, char_id=73, chance=50),
                        dict(wave=2, slot=0, material_id=1001, chance=50)])
        self.catalog[41]["param"]["em_cnat"].update(em_cnattypeid=9, em_cnat_dropitem=1.5)
        preview = self.post("request_mypage_battle_start", **self.start)["area_param"]["battle_array"]
        self.assertEqual((preview[0]["drop_drm"], preview[1]["drop_item"]), (0.5, 0.75))
        with patch("game.battle_drops.secrets.randbelow", return_value=60):
            waves = self.post("request_battleSeq", **self.start, help_user_id=0)["battle_sequence"]
        self.assertEqual([[d["type"] for d in w["drop_array"]] for w in waves], [[], [5, 54]])

    def test_sequence_pins_the_winning_drop_without_granting_before_clear(self):
        self.configure([dict(wave=1, slot=0, char_id=73, chance=100)])
        seq = self.post("request_battleSeq", **self.start, help_user_id=0)
        first, last = seq["battle_sequence"]
        self.assertEqual(first["drop_array"], [dict(type=1, slot=0, val1=73, val2=1)])
        self.assertEqual(last["drop_array"], [dict(type=54, slot=0)])
        self.configure([dict(wave=2, slot=0, char_id=89, chance=100)])
        self.assertEqual(self.post("request_battleSeq", **self.start, help_user_id=0), seq)
        self.post("request_battle_clr", **self.clear, expected=400)
        self.post("request_useStamina", **self.start, use_stamina=-1)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 1)
        self.assertEqual(self.post("request_battleSeq", **self.start, help_user_id=0), seq)
        result = self.post("request_battle_clr", **self.clear)
        self.assertEqual(result["first_flag"], [1])
        self.assertEqual([(r["char_id"], r["lv"]) for r in result["chara_array"]], [(73, 1)])
        self.post("request_battle_clr", **self.clear, expected=400)
        self.assertEqual(sorted(r["char_id"] for r in self.post("request_stock")["stock_array"]), [41, 73])

    def test_auto_sale_returns_the_consumed_unit_and_credits_only_the_paid_clear(self):
        self.catalog[73]["param"].update(em_money=234, anitama=3, anitama_awake=5)
        self.configure([dict(wave=i, slot=0, char_id=73, chance=100) for i in (1, 2)])
        self.post("request_user_stock_chara_setting_update", em_id=73, auto_sell=True, auto_awake=False)
        before = wallet.balance(self.db, "1")
        seq = self.post("request_battleSeq", **self.start, help_user_id=-1)
        self.post("request_useStamina", **self.start, use_stamina=-1)
        self.assertEqual(self.post("request_battleSeq", **self.start, help_user_id=-1), seq)
        self.assertEqual(wallet.balance(self.db, "1"), before)
        result = self.post("request_battle_clr", **self.clear)
        self.assertEqual([(unit["char_id"], unit["serial_no"], unit["auto_sell_awake_ret"])
                          for unit in result["chara_array"]], [(73, 0, True), (73, 1, True)])
        self.assertEqual((result["first_flag"], result["get_money"]), ([1, 0], 93))
        self.post("request_battle_clr", **self.clear, expected=400)
        self.assertEqual([u["awake_param"]["lv"] for u in result["chara_array"]], [1, 1])
        self.assertEqual(wallet.balance(self.db, "1"),
                         dict(money=before["money"]+93+2*234, anitama=before["anitama"]+16))
        self.assertEqual(self.post("request_num_stock_chara")["num"], 1)
        found = next(row for row in self.post("request_dukan")["chara_array"] if row["param"]["em_id"] == 73)
        self.assertTrue(found["find_flag"])
        self.assertFalse(found["got_flag"])
        self.post("request_user_stock_chara_setting_update", em_id=73, auto_sell=False, auto_awake=False)
        self.post("request_battleSeq", **self.start, help_user_id=-1)
        self.post("request_useStamina", **self.start, use_stamina=-1)
        next_clear = self.post("request_battle_clr", **self.clear)
        self.assertEqual(next_clear["first_flag"], [0, 0])
        self.assertEqual([u["serial_no"] for u in next_clear["chara_array"]], [2, 3])

    def test_auto_awake_keeps_first_copy_and_consumes_only_later_drops_once(self):
        self.catalog[73]["awake_param"]["lv"] = 1
        self.configure([dict(wave=i, slot=0, char_id=73, chance=100) for i in (1, 2)])
        self.post("request_user_stock_chara_setting_update", em_id=73, auto_sell=False, auto_awake=True)
        before = wallet.balance(self.db, "1")
        self.post("request_battleSeq", **self.start, help_user_id=-1)
        self.post("request_useStamina", **self.start, use_stamina=-1)
        result = self.post("request_battle_clr", **self.clear)
        self.assertEqual([u["auto_sell_awake_ret"] for u in result["chara_array"]], [False, True])
        self.assertEqual(result["first_flag"], [1, 0])
        self.post("request_battle_clr", **self.clear, expected=400)
        kept, = [u for u in self.post("request_stock")["stock_array"] if u["char_id"] == 73]
        # The duplicate contributes its own awakening level plus one.
        self.assertEqual((kept["serial_no"], kept["awake_param"]["lv"]), (0, 3))
        self.assertEqual(wallet.balance(self.db, "1"), dict(before, money=before["money"]+93))

    def test_malformed_drop_tables_cannot_start(self):
        valid = dict(wave=1, slot=0, char_id=73, chance=100)
        for drops in (None, [valid, valid], [dict(valid, wave=3)], [dict(valid, wave=0)],
                      [dict(valid, slot=1)], [dict(valid, chance=True)], [dict(valid, chance=-1)],
                      [dict(valid, chance=101)], [dict(valid, char_id=88)], [dict(valid, chance=0.7)],
                      [dict(valid, material_id=2)], [dict(valid, quantity=7)]):
            with self.subTest(drops=drops):
                self.configure(drops)
                self.post("request_mypage_battle_start", **self.start, expected=400)
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 20)

    def test_four_and_five_star_daruma_use_distinct_icons_and_both_grant_units(self):
        self.catalog[73]["star_level"] = 4
        self.catalog[89]["star_level"] = 5
        self.configure([dict(wave=1, slot=0, char_id=73, chance=100),
                        dict(wave=2, slot=0, char_id=89, chance=100)])
        seq = self.post("request_battleSeq", **self.start, help_user_id=0)
        self.assertEqual([wave["drop_array"][0]["type"] for wave in seq["battle_sequence"]], [2, 3])
        self.post("request_useStamina", **self.start, use_stamina=-1)
        result = self.post("request_battle_clr", **self.clear)
        self.assertEqual([unit["char_id"] for unit in result["chara_array"]], [73, 89])
        self.assertEqual(result["evo_item_array"], [])

    def test_capacity_is_checked_on_debit_and_again_on_clear(self):
        self.configure([dict(wave=i, slot=0, char_id=73, chance=100) for i in (1, 2)])
        seq = self.post("request_battleSeq", **self.start, help_user_id=0)
        with database.activities.transaction(self.db) as tx:
            batch = gacha.GrantBatch(database.gacha.GachaTransaction(tx.definition_connection()), "1", self.catalog)
            for _ in range(98):
                batch.grant(41)
        self.post("request_useStamina", **self.start, use_stamina=-1, expected=400)
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 20)
        with database.activities.transaction(self.db) as tx:
            tx.put("1", "capacity", 1)
        self.post("request_useStamina", **self.start, use_stamina=-1)
        with database.activities.transaction(self.db) as tx:
            gacha.GrantBatch(database.gacha.GachaTransaction(tx.definition_connection()), "1", self.catalog).grant(41)
        before = self.post("request_update_money")
        self.post("request_battle_clr", **self.clear, expected=400)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 100)
        self.assertTrue(self.post("request_battle_return_check", return_key=seq["return_key"])["battle"])
        self.assertEqual(self.post("request_update_money"), before)
        with database.activities.transaction(self.db) as tx:
            tx.put("1", "capacity", 2)
        self.assertEqual(self.post("request_battle_clr", **self.clear)["first_flag"], [1, 0])
        self.assertEqual(self.post("request_num_stock_chara")["num"], 102)

    def test_removed_drop_definition_blocks_settlement_until_restored(self):
        self.configure([dict(wave=i, slot=0, char_id=char, chance=100) for i, char in enumerate((73, 89), 1)])
        self.post("request_battleSeq", **self.start, help_user_id=0)
        previous = self.catalog[89]["collection_no"]
        self.catalog[89]["collection_no"] = 0
        self.post("request_useStamina", **self.start, use_stamina=-1, expected=400)
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 20)
        self.catalog[89]["collection_no"] = previous
        self.post("request_useStamina", **self.start, use_stamina=-1)
        self.catalog[89]["collection_no"] = 0
        self.post("request_battle_clr", **self.clear, expected=400)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 1)
        self.catalog[89]["collection_no"] = previous
        self.assertEqual(self.post("request_battle_clr", **self.clear)["first_flag"], [1, 1])

    def test_preview_cannot_reroll_by_switching_areas_and_debit_consumes_roll(self):
        self.configure([dict(wave=1, slot=0, char_id=73, chance=33)])
        path = self.db.runtime / "battle_v63000.json"
        first, = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps([first, dict(first, area_id=18, drops=[])]), encoding="utf-8")
        preview = self.post("request_mypage_battle_start", **self.start)["area_param"]
        self.assertEqual(preview["battle_array"][0]["drop_drm"], 0.33)

        def drops():
            return self.post("request_battleSeq", **self.start, help_user_id=0)["battle_sequence"][0]["drop_array"]

        with patch("game.battle_drops.secrets") as random:
            random.randbelow.side_effect = [33, 32]
            self.assertEqual(drops(), [])
            self.post("request_battleSeq", cam_mode=False, area_id=18, help_user_id=0)
            self.assertEqual(drops(), [])
            self.post("request_useStamina", **self.start, use_stamina=-1)
            self.assertEqual(self.post("request_battle_clr", **self.clear)["chara_array"], [])
            self.assertEqual(drops(), [dict(type=1, slot=0, val1=73, val2=1)])

    def material(self, icon=5):
        server = SimpleNamespace(db=self.db, character_catalog=self.catalog)
        state = campaigns.gifts(server)
        definitions = [dict(id=777, category=3, icon=icon, price=5, anitama=1, name="素材", description="説明")]
        campaigns.gifts(server, dict(rows=[], materials=definitions, expected=state["revision"]))

    def test_evolution_drop_uses_published_icon_and_increases_saleable_stock(self):
        self.material()
        self.configure([dict(wave=1, slot=0, char_id=73, chance=100),
                        dict(wave=2, slot=0, material_id=777, chance=100)])
        preview = self.post("request_mypage_battle_start", **self.start)["area_param"]
        self.assertEqual([(w["drop_drm"], w["drop_item"]) for w in preview["battle_array"]], [(1, 0), (0, 1)])
        seq = self.post("request_battleSeq", **self.start, help_user_id=0)
        self.assertEqual(seq["battle_sequence"][1]["drop_array"], [dict(type=5, slot=0, val1=777, val2=-1),
                                                                  dict(type=54, slot=0)])
        self.post("request_useStamina", **self.start, use_stamina=-1)
        self.assertEqual(self.post("request_evo_item_stock")["item_array"], [])
        result = self.post("request_battle_clr", **self.clear)
        self.assertEqual(result["first_flag"], [1])
        self.assertEqual(result["evo_item_array"], [dict(ctgry_id=3, icon_id=5, price=5, evolveitem_name="素材",
                                                          evolveitem_message="説明", got_flag=True)])
        item, = self.post("request_evo_item_stock")["item_array"]
        self.assertEqual((item["evo_item_id"], item["evo_item_num"]), (777, 1))
        receipt = self.post("request_sell_evo_item", evo_item_id=777, evo_item_num=1)
        self.assertEqual((receipt["sell_money"], receipt["sell_anitama"]), (5, 1))

    def test_material_unpublished_invalid_or_changed_cannot_charge_or_pay_a_partial_reward(self):
        self.configure([dict(wave=1, slot=0, char_id=73, chance=100),
                        dict(wave=2, slot=0, material_id=777, chance=100)])
        self.post("request_mypage_battle_start", **self.start, expected=400)
        self.post("request_battleSeq", **self.start, help_user_id=0, expected=400)
        self.material(icon=65)
        self.post("request_mypage_battle_start", **self.start, expected=400)
        self.post("request_battleSeq", **self.start, help_user_id=0, expected=400)
        self.material()
        preview = self.post("request_mypage_battle_start", **self.start)["area_param"]
        self.assertEqual(preview["battle_array"][1]["drop_item"], 1)
        self.post("request_battleSeq", **self.start, help_user_id=0)
        self.material(icon=6)
        self.post("request_useStamina", **self.start, use_stamina=-1, expected=400)
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 20)
        self.material()
        self.post("request_useStamina", **self.start, use_stamina=-1)
        self.material(icon=6)
        self.post("request_battle_clr", **self.clear, expected=400)
        self.assertEqual(self.post("request_evo_item_stock")["item_array"], [])
        self.assertEqual(self.post("request_num_stock_chara")["num"], 1)

    def test_per_material_capacity_checks_the_combined_amount(self):
        self.material()
        fixtures.insert_evolution_item(self.db, "1", 777, 98, 123, (3, 5, 5, 1, "素材", "説明"))
        self.configure([dict(wave=i, slot=0, material_id=777, chance=100) for i in (1, 2)])
        self.post("request_battleSeq", **self.start, help_user_id=0)
        self.post("request_useStamina", **self.start, use_stamina=-1, expected=400)
        self.assertEqual(self.post("request_mypage")["user_status"]["stamina"], 20)
        self.post("request_sell_evo_item", evo_item_id=777, evo_item_num=1)
        self.post("request_useStamina", **self.start, use_stamina=-1)
        items = self.post("request_battle_clr", **self.clear)["evo_item_array"]
        self.assertEqual([item["icon_id"] for item in items], [5, 5])
        self.assertEqual(self.post("request_evo_item_stock")["item_array"][0]["evo_item_num"], 99)

    def test_disconnect_after_signed_clear_replays_only_the_same_paid_result(self):
        self.configure([dict(wave=1, slot=0, char_id=73, chance=100)])
        seq = self.post("request_battleSeq", **self.start, help_user_id=0)
        self.post("request_useStamina", **self.start, use_stamina=-1)
        clear = dict(self.clear, btlclr_json='{"area_id":17}')
        barrier = threading.Barrier(2, timeout=10)

        def finish(_):
            barrier.wait()
            return self.post("request_battle_clr", **clear)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, retry = pool.map(finish, range(2))
        self.assertEqual(first, retry)
        self.assertEqual(first["clr_num"], 1)
        self.assertEqual([unit["char_id"] for unit in first["chara_array"]], [73])
        self.assertEqual(self.post("request_num_stock_chara")["num"], 2)
        self.assertFalse(self.post("request_battle_return_check", return_key=seq["return_key"])["battle"])
        self.post("request_battle_clr", **dict(clear, puzzle_mission_clear_num=1), expected=400)
        self.post("request_battle_clr", **self.clear, expected=400)
        self.post("request_battleSeq", **self.start, help_user_id=0)
        self.post("request_battle_clr", **clear, expected=400)
        self.post("request_useStamina", **self.start, use_stamina=-1)
        self.assertEqual(self.post("request_battle_clr", **clear)["clr_num"], 2)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 3)

    def test_concurrent_clear_produces_one_usable_unit_and_retains_discovery_after_synthesis(self):
        with database.activities.transaction(self.db) as tx:
            wallet.change(tx, "1", money=10000)
        self.configure([dict(wave=1, slot=0, char_id=73, chance=100)])
        self.post("request_battleSeq", **self.start, help_user_id=0)
        self.post("request_useStamina", **self.start, use_stamina=-1)
        barrier = threading.Barrier(2)

        def finish():
            barrier.wait(10)
            return self.post("request_battle_clr", **self.clear, expected=(0, 400))

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(finish) for _ in range(2)]
            results = [job.result() for job in jobs]
        result, = [entry for entry in results if entry and entry.get("chara_array")]
        unit, = result["chara_array"]
        self.assertEqual(self.post("request_num_stock_chara")["num"], 2)
        material = dict(char_id=73, serial_no=unit["serial_no"])
        body = dict(char_id=41, serial_no=0, material=[material])
        increased = self.post("request_synth", synth_json=json.dumps(body))
        self.assertGreater(increased["new_param"]["exp"], 0)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 1)
        found = next(row for row in self.post("request_dukan")["chara_array"] if row["param"]["em_id"] == 73)
        self.assertTrue(found["find_flag"])
        self.assertFalse(found["got_flag"])
