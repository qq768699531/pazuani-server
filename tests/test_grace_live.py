"""StockChara / INetReqGrace* round trips using the signed v63000 routes."""
from game import character_inventory
import copy
import json

from tests import inventory_fixtures
from client.network_response import NETWORK_RESPONSE_ID
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from database import core
from database.activities import Activities
from database.character import CharacterInventoryTransaction
from game import character_definitions
from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase


def ability(i):
    return dict(em_grace_id=i, em_icon_id=1, em_effect_id=12, em_rarity=1,
                em_name=f"ability {i}", em_explain=f"test {i}")


class GraceTests(SignedRequestCase):
    def setUp(self):
        test_campaign_protocol.CampaignProtocolTests.setUp(self)
        self.target = dict(chara_id=1, chara_serial_no=0)
        self.slots()

    def slots(self, *ids):
        with core.transaction(self.db, CharacterInventoryTransaction) as tx:
            main = character_inventory.stock_instance(tx, "1", 1, 0)
            main.update(grace_num=2, grace=[ability(i) for i in ids])
            tx.update_character("1", 1, 0, main)

    def fox(self, i, char=4039, sn=0, **flags):
        unit = character_definitions.stock_character(self.catalog, char, sn, db=self.db)
        unit.update(grace_num=1, grace=[ability(i)])
        unit.update(flags)
        inventory_fixtures.grant(self.db, "1", unit)
        return char, sn

    def synth(self, ids, left=(-1, -1), right=(-1, -1), **args):
        return self.post("request_grace_hoju_synthesis", **self.target,
                         fox_chara_id1=left[0], fox_chara_serial_no1=left[1],
                         fox_chara_id2=right[0], fox_chara_serial_no2=right[1],
                         grace_id_array=json.dumps(ids), **args)

    def stock(self):
        return {(row["char_id"], row["serial_no"]): row
                for row in self.post("request_stock")["stock_array"]}

    def test_favorite_fox_retry_preserves_source_and_target_after_stock_refresh(self):
        # Android 6.3.0 resends the same selection on OK in the orb screen.
        fox = self.fox(4101, favorites=1)
        before = self.stock()
        for _ in range(2):
            self.synth([4101, -1], left=fox, expected=NETWORK_RESPONSE_ID.RETCODE_FAVORITE_ERROR)
        self.assertEqual(self.stock(), before)

    def test_black_fox_keeps_its_orb_through_gold_and_silver_until_consumed(self):
        source = self.fox(33, 4041)
        for next_id in (4040, 4039, None):
            self.synth([33, -1], left=source)
            stock = self.stock()
            self.assertNotIn(source, stock)
            self.assertEqual(stock[1, 0]["grace"][0], ability(33))
            if next_id:
                source, = set(stock) - {(1, 0)}
                self.assertEqual(source[0], next_id)
                self.assertEqual(stock[source]["grace"], [ability(33)])
            else:
                self.assertEqual(set(stock), {(1, 0)})

    def test_one_fox_in_second_panel_and_empty_padding_round_trip(self):
        fox = self.fox(33)
        self.synth([33, -1], right=fox)
        stock = self.stock()
        self.assertNotIn(fox, stock)
        only = stock[1, 0]
        self.assertEqual(only["grace"][0], ability(33))
        self.assertEqual(only["grace"][1]["em_grace_id"], -1)
        with core.transaction(self.db, CharacterInventoryTransaction, write=False) as tx:
            self.assertEqual(character_inventory.stock_instance(tx, "1", 1, 0)["grace"], [ability(33)])

    def offer(self, *ids):
        from game import grace
        with core.transaction(self.db, Activities) as tx:
            options = [ability(i) for i in ids]
            self.assertEqual(grace.offer(tx, "1", 1, 0, options), options)

    def equip(self, ids, **args):
        return self.post("request_grace_equip", **self.target, grace_id_array=json.dumps(ids), **args)

    def test_battle_replacement_is_limited_to_the_last_offer_and_consumed_once(self):
        self.slots(1, 2)
        self.offer(3, 4)
        self.offer(5, 6)
        self.equip([1, 3], expected=400)
        self.equip([5, 5], expected=400)
        self.equip([1, 5])
        self.equip([1, 5])
        self.equip([1, 6], expected=400)
        self.equip([5, 1])
        self.assertEqual(self.stock()[1, 0]["grace"], [ability(5), ability(1)])

    def test_grace_summon_and_rest_affect_only_the_equipped_character_in_battle(self):
        from game import grace
        def battle():
            return self.post("request_battle_compo", help=-1, discovery=0, big_boss=False)["equip_array"][0]

        baseline = battle()["skill"]
        summon = grace.ability(1, 8)
        rest = grace.ability(2, 12, kind="rest")
        with core.transaction(self.db, Activities) as tx:
            grace.offer(tx, "1", 1, 0, [summon, rest])
        self.equip([summon["em_grace_id"], rest["em_grace_id"]])
        unit = battle()
        self.assertEqual(unit["grace"], [summon, rest])
        self.assertEqual(unit["skill"][:-2], baseline)
        red, blue = unit["skill"][-2:]
        self.assertEqual((red["em_cnattypeid"], red["em_cnat_red"], red["em_cnat_blue"]), (4, 0.08, 0))
        self.assertEqual((blue["em_cnattypeid"], blue["em_cnat_red"], blue["em_cnat_blue"],
                          blue["em_cnat_pink"]), (15, 1, 0.88, 100))
        self.assertEqual(battle()["skill"], unit["skill"])
        purple = grace.ability(5, 10, kind="rest")
        with core.transaction(self.db, Activities) as tx:
            grace.offer(tx, "1", 1, 0, [purple])
        self.equip([purple["em_grace_id"], rest["em_grace_id"]])
        self.assertEqual(battle()["skill"][-2]["em_cnat_purple"], 0.90)
        self.assertEqual(battle()["skill"][-1], blue)

    def test_same_form_copy_opens_slot_without_admin_instance_changes(self):
        with core.transaction(self.db, CharacterInventoryTransaction) as tx:
            target = character_inventory.stock_instance(tx, "1", 1, 0)
            target.update(grace_num=0, grace=[])
            tx.update_character("1", 1, 0, target)
        duplicate = character_definitions.stock_character(self.catalog, 1, 1, db=self.db)
        inventory_fixtures.grant(self.db, "1", duplicate)
        self.assertTrue(self.stock()[1, 1]["isGraceSynthesis"])
        payload = dict(char_id=1, serial_no=0, material=[dict(char_id=1, serial_no=1)])
        result = self.post("request_grace_synth", synth_json=json.dumps(payload))
        main = result["new_param"]
        self.assertEqual(main["grace_num"], 1)
        self.assertEqual(main["grace"][0]["em_grace_id"], -1)
        self.assertEqual(self.stock(), {(1, 0): main})
        self.synth([2], left=self.fox(2, 4041))
        self.assertEqual(self.stock()[1, 0]["grace"], [ability(2)])

    def test_two_fox_replacement_rolls_back_invalid_choices_and_protects_materials(self):
        self.slots(1, 2)
        left = self.fox(3)
        right = self.fox(4, 4040)
        favorite = self.fox(5, 4041, favorites=1)
        before = self.stock()
        self.synth([3, 5], left, favorite, expected=NETWORK_RESPONSE_ID.RETCODE_FAVORITE_ERROR)
        self.synth([3, 99], left, right, expected=400)
        self.synth([3, 2], left, right, expected=400)
        self.synth([3, 3], left, left, http=400)
        self.synth([3, 2], left, (-1, 0), http=400)
        self.synth([3, True], left, http=400)
        self.synth([3], left, expected=400)
        self.assertEqual(self.stock(), before)
        self.synth([4, 3], left, right)
        self.synth([4, 3], left, right, expected=400)
        self.assertEqual(set(self.stock()), {(1, 0), favorite, (4039, 1)})
        self.assertEqual(self.stock()[1, 0]["grace"], [ability(4), ability(3)])

    def test_decline_use_on_wrong_unit_stale_offer_and_fox_change(self):
        self.offer(1)
        other = self.fox(2)
        self.post("request_grace_equip", chara_id=other[0], chara_serial_no=other[1],
                  grace_id_array="[1]", expected=400)
        self.equip([-1, -1])
        self.equip([1, -1], expected=400)
        self.offer(1)
        self.slots(3)
        self.equip([1, -1], expected=400)
        self.offer(1)
        self.synth([3, 2], right=other)
        self.equip([3, 1], expected=400)
        self.assertEqual(self.stock()[1, 0]["grace"], [ability(3), ability(2)])
        self.offer(1)
        self.offer()
        self.equip([3, 1], expected=400)

    def test_rolled_scout_and_life_effects_use_the_client_turn_and_pink_fields(self):
        from game import grace
        for rank, turns in ((10, 1), (11, 2), (12, 3)):
            scout = grace.ability(1, rank, kind="scout")
            with patch("game.grace.secrets.randbelow", return_value=4):
                self.assertEqual(grace.roll_ability(1, rank), scout)
            with core.transaction(self.db, Activities) as tx:
                grace.offer(tx, "1", 1, 0, [scout, grace.ability(1, rank, kind="life_rest")])
            life = grace.ability(1, rank, kind="life_rest")
            self.equip([scout["em_grace_id"], life["em_grace_id"]])
            member = self.post("request_battle_compo", help=-1, discovery=0, big_boss=False)["equip_array"][0]
            scout_skill, life_skill = member["skill"][-2:]
            self.assertEqual((scout_skill["em_cnattypeid"], scout_skill["em_cnat_countup"]), (12, turns))
            self.assertEqual((life_skill["em_cnattypeid"], life_skill["em_cnat_pink"],
                              life_skill["em_cnat_red"]), (15, 100 - rank, 1))

    def test_equipped_drop_abilities_follow_the_selected_serial_instead_of_the_species(self):
        from game import grace, puzzle_rules
        duplicate = character_definitions.stock_character(self.catalog, 1, 1, db=self.db)
        inventory_fixtures.grant(self.db, "1", duplicate)
        options = [grace.ability(3, 10, kind=k) for k in ("recruit", "training")]
        with core.transaction(self.db, Activities) as tx:
            grace.offer(tx, "1", 1, 0, options)
        self.equip([o["em_grace_id"] for o in options])

        def rates():
            with core.transaction(self.db, Activities) as tx:
                return puzzle_rules.reward_rates(tx, "1", self.catalog)

        self.assertEqual(rates(), {"daruma": 11000, "material": 11000})
        self.post("request_equip", equip_tbl_id=0, tbl_id0_id0=1, tbl_id0_sn0=1)
        self.assertEqual(rates(), {})

    def test_formation_and_storage_exclude_foxes(self):
        fox = self.fox(6)
        with core.transaction(self.db, CharacterInventoryTransaction) as tx:
            tx.replace_formation("1", 0, [dict(id=1, sn=0), dict(id=fox[0], sn=0), None, None, None])
        self.synth([6, -1], left=fox, expected=400)
        with core.transaction(self.db, CharacterInventoryTransaction) as tx:
            tx.replace_formation("1", 0, [dict(id=1, sn=0), None, None, None, None])
            tx.move_character("1", *fox, store=True)
        self.synth([6, -1], left=fox, expected=400)
        with core.transaction(self.db, CharacterInventoryTransaction, write=False) as tx:
            self.assertEqual(character_inventory.stock_instance(tx, "1", *fox, stored=True)["grace"], [ability(6)])

    def test_two_targets_competing_for_reversed_foxes_get_one_complete_result(self):
        duplicate = character_definitions.stock_character(self.catalog, 1, 1, db=self.db)
        duplicate.update(grace_num=2, grace=[])
        inventory_fixtures.grant(self.db, "1", duplicate)
        foxes = [self.fox(3), self.fox(4, 4040)]
        ready = Barrier(2, timeout=10)

        def spend(serial):
            client = copy.copy(self)
            client.target = dict(chara_id=1, chara_serial_no=serial)
            ready.wait()
            client.synth([3, 4] if serial == 0 else [4, 3], foxes[serial], foxes[1 - serial], expected=(0, 400))
            return client.last_header["id"]

        with ThreadPoolExecutor(2) as workers:
            results = list(workers.map(spend, (0, 1)))
        self.assertCountEqual(results, [0, 400])
        stock = self.stock()
        self.assertEqual(set(stock), {(1, 0), (1, 1), (4039, 1)})
        winner = results.index(0)
        self.assertEqual(stock[1, winner]["grace"], [ability(3 + winner), ability(4 - winner)])
        self.assertEqual([g["em_grace_id"] for g in stock[1, 1 - winner]["grace"]], [-1, -1])

    def test_competing_requests_cannot_spend_one_fox_or_battle_offer_twice(self):
        fox = self.fox(8)

        def spend(_):
            client = copy.copy(self)
            client.synth([8, -1], left=fox, expected=(0, 400))
            return client.last_header["id"]

        def claim(i):
            client = copy.copy(self)
            client.equip([8, i], expected=(0, 400))
            return client.last_header["id"]

        with ThreadPoolExecutor(2) as workers:
            self.assertCountEqual(workers.map(spend, range(2)), [0, 400])
            self.offer(9, 10)
            self.assertCountEqual(workers.map(claim, [9, 10]), [0, 400])
        self.assertNotIn(fox, self.stock())
        self.assertIn(self.stock()[1, 0]["grace"], ([ability(8), ability(9)], [ability(8), ability(10)]))

    def test_fox_cannot_be_powerup_material_or_target_even_without_a_grace(self):
        plain = character_definitions.stock_character(self.catalog, 4039, 0, db=self.db)
        inventory_fixtures.grant(self.db, "1", plain)
        duplicate = character_definitions.stock_character(self.catalog, 1, 1, db=self.db)
        inventory_fixtures.grant(self.db, "1", duplicate)
        before = self.stock()
        source = dict(char_id=4039, serial_no=0)
        other = dict(char_id=1, serial_no=1)
        for base, material in ((source, other), (other, source)):
            body = dict(base, material=[material])
            self.post("request_synth", synth_json=json.dumps(body), expected=400)
        target = dict(em_id=4039, serial_no=0)
        self.post("request_chara_costume_list", **target, awake=0, expected=400)
        self.post("request_costume_change", **target, costume_change_id=8528, expected=400)
        self.assertEqual(self.stock(), before)

    def test_fox_is_not_a_recipient_even_when_it_carries_a_grace(self):
        recipient = self.fox(6)
        other = self.fox(8, 4041)
        self.target = dict(chara_id=recipient[0], chara_serial_no=recipient[1])
        self.synth([8], left=other, expected=400)
        self.assertEqual(self.stock()[recipient]["grace"], [ability(6)])
        self.assertIn(other, self.stock())

    def test_auto_awakening_does_not_consume_a_drawn_fox(self):
        from game import gacha
        from tests import fixtures
        plain = character_definitions.stock_character(self.catalog, 4039, 0, db=self.db)
        inventory_fixtures.grant(self.db, "1", plain)
        self.post("request_user_stock_chara_setting_update", em_id=4039, auto_sell=False, auto_awake=True)
        fixtures.open_pool(self.db, "friend", [4039])
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "friend", 100)
        draw, = gacha.draw(self.db, "1", 1, "fox", catalog=self.catalog)
        self.assertFalse(draw["auto_sell_awake_ret"])
        self.assertEqual(set(self.stock()), {(1, 0), (4039, 0), (4039, 1)})

    def test_unchanged_target_or_unloaded_fox_does_not_count_as_a_hoju_synthesis(self):
        self.slots(1, 2)
        card = character_definitions.stock_character(self.catalog, 4039, 0, db=self.db)
        inventory_fixtures.grant(self.db, "1", card)
        self.assertEqual(self.stock()[4039, 0]["grace"], [])
        self.synth([1, 2], (4039, 0), expected=400)
        self.synth([1, 2], expected=400)
        self.assertIn((4039, 0), self.stock())


class GraceProgressionTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    def clear(self, area, campaign):
        args = dict(area_id=area, cam_mode=campaign)
        self.post("request_battleSeq", **args, help_user_id=-1)
        self.post("request_useStamina", **args, use_stamina=-1)
        return self.post("request_battle_clr", btlclr_json=json.dumps(args))

    def test_new_save_to_two_equipped_graces_through_signed_requests(self):
        # Only the random rolls are fixed. Every card, slot and effect comes from a paid victory.
        drops = [self.clear(2001, False)["chara_array"][0] for _ in range(3)]
        self.assertEqual([u["char_id"] for u in drops], [21, 21, 21])
        self.assertTrue(all(u["isGraceSynthesis"] for u in drops))
        keys = [dict(char_id=21, serial_no=u["serial_no"]) for u in drops]
        req = dict(keys[0], material=keys[1:])
        unit = self.post("request_grace_synth", synth_json=json.dumps(req))["new_param"]
        self.assertEqual(unit["grace_num"], 2)
        serial = unit["serial_no"]
        self.post("request_equip", equip_tbl_id=0, tbl_id0_id0=21, tbl_id0_sn0=serial)
        stages = self.post("request_mypage_stage", cam_mode=True, adv_event_mode=False)["stage_array"]
        road, = [s for s in stages if s["mode_grace"]]
        area = self.post("request_mypage_area", stage_id=road["stage_id"], cam_mode=True)["area_array"][0]
        with patch("game.grace_battles.secrets.randbelow", return_value=0):
            result = self.clear(area["area_id"], True)
        choice, = result["grace_array"]
        fox, = result["chara_array"]
        orb, = fox["grace"]
        target = dict(chara_id=21, chara_serial_no=serial)
        self.post("request_grace_equip", **target, grace_id_array=json.dumps([choice["em_grace_id"], -1]))
        both = json.dumps([choice["em_grace_id"], orb["em_grace_id"]])
        self.post("request_grace_equip", **target, grace_id_array=both, expected=400)
        self.post("request_grace_hoju_synthesis", **target, grace_id_array=both,
                  fox_chara_id1=fox["char_id"], fox_chara_serial_no1=fox["serial_no"],
                  fox_chara_id2=-1, fox_chara_serial_no2=-1)
        party = self.post("request_battle_compo", session_id="resumed", help=-1, discovery=0, big_boss=False)
        leader = party["equip_array"][0]
        self.assertEqual(leader["grace"], [choice, orb])
        self.assertEqual([s["em_cnat_red"] for s in leader["skill"][-2:]], [0.01, 0.01])
        self.assertEqual(self.post("request_num_stock_chara")["num"], 2)


class GraceEffectTests(unittest.TestCase):
    def test_damage_conditions_preserve_matching_colors_and_do_not_override_native_skills(self):
        from game import grace
        unit = dict(skill=[dict(em_cnattypeid=101)],
                    grace=[grace.ability(1, 12, kind="erase"), grace.ability(2, 12, kind="combo")])
        grace.project_skills(unit)
        native, erase, combo = unit["skill"]
        self.assertEqual(native["em_cnattypeid"], 101)
        self.assertEqual((erase["em_cnattypeid"], erase["em_cnat_ci"], erase["em_cnat_red"],
                          erase["em_cnat_blue"]), (42, 10, 1.36, 1))
        self.assertEqual((combo["em_cnattypeid"], combo["em_cnat_ci"], combo["em_cnat_leaderat"],
                          combo["em_cnat_countup"]), (80, 4, 8, 2))
        self.assertEqual((combo["em_cnat_red"], combo["em_cnat_blue"],
                          combo["em_cnat_cf"], combo["em_cnat_bossget"]), (0, 1, 0.12, 0.24))

    def test_life_summon_health_special_and_robe_have_distinct_wire_units(self):
        from game import grace
        for kind, raw, field, value in (("life_summon", 4, "pink", 10), ("health", 31, "purple", 1.1),
                                        ("special", 34, "cf", 1.1), ("robe", 3, "purple", 0.1)):
            with self.subTest(kind=kind):
                unit = dict(skill=[], grace=[grace.ability(5, 10, kind=kind)])
                grace.project_skills(unit)
                skill, = unit["skill"]
                self.assertEqual((skill["em_cnattypeid"], skill["em_cnat_" + field]), (raw, value))

    def test_experience_turn_manipulation_and_combo_time_are_not_color_multipliers(self):
        from game import grace
        for kind, raw, field, value in (("xp", 21, "cf", 1.1), ("chain", 26, "cf", 0.1),
                                        ("recovery", 95, "cf", 1.1),
                                        ("failed_scout", 92, "countup", 3)):
            with self.subTest(kind=kind):
                unit = dict(skill=[], grace=[grace.ability(2, 10, kind=kind)])
                grace.project_skills(unit)
                skill, = unit["skill"]
                self.assertEqual((skill["em_cnattypeid"], skill["em_cnat_" + field]), (raw, value))
                if kind == "failed_scout":
                    self.assertEqual(skill["em_cnat_leaderat"], 1)
                    self.assertEqual((skill["em_cnat_red"], skill["em_cnat_purple"]), (1, 1))
                if kind == "xp":
                    self.assertEqual(grace.reward_skill(raw, 10), {"em_cnat_cf": 1.1})

    def test_counter_dodge_followup_disruption_and_hp_scaling(self):
        from game import grace
        for kind, raw, fields in (
                ("attack", 98, {"leaderdf": 0, "dropitem": 1.0, "bossget": 0.10, "countup": 0}),
                ("counter", 38, {"ci": 20, "cf": 1.0}),
                ("dodge", 14, {"leaderdf": 0.1}),
                ("double", 28, {"cf": 0.2}),
                ("disrupt", 27, {"ci": 1, "dropdaruma": 0.3, "dropitem": 0.05, "dropbox": 0.05}),
                ("force", 51, {"red": 1, "blue": 1.1, "ci": 100, "cf": 0.001})):
            with self.subTest(kind=kind):
                unit = dict(skill=[], grace=[grace.ability(2, 10, kind=kind)])
                grace.project_skills(unit)
                skill, = unit["skill"]
                self.assertEqual(skill["em_cnattypeid"], raw)
                self.assertEqual({k: skill["em_cnat_" + k] for k in fields}, fields)
                self.assertIsNone(grace.reward_skill(raw, 10))

    def test_rank_and_attribute_variants_keep_distinct_ids_and_complete_skill_parameters(self):
        from game import grace, skill_definitions
        variants = {}
        for rank in range(1, 13):
            for icon in range(1, 6):
                for kind in ("summon", "rest", "life_summon", "life_rest", "scout", "health", "robe",
                             "special", "combo", "erase", "recruit", "training", "spy", "xp", "chain",
                             "recovery", "failed_scout", "attack", "counter", "dodge", "double",
                             "disrupt", "force"):
                    item = grace.ability(icon, rank, kind=kind)
                    self.assertEqual(variants.setdefault(item["em_grace_id"], item), item)
                    self.assertIn(item["em_icon_id"], range(1, 6))
                    unit = dict(skill=[], grace=[item])
                    grace.project_skills(unit)
                    skill, = unit["skill"]
                    skill_definitions.validate_skill(skill, "skill")
        # Seven five-color variants, sixteen effects independent of attack color.
        self.assertEqual(len(variants), (7 * 5 + 16) * 12)
