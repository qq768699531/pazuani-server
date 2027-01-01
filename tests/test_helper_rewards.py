"""Battle rewards use only the actual leader lent by another account."""

import json
from unittest.mock import patch

from tests import inventory_fixtures, player_fixtures
from game import character_definitions, character_inventory, grace
from tests import test_campaign_protocol
from tests.test_cat_battles import OPEN
from tests.test_simulated_routes import SignedRequestCase


class HelperRewardTests(SignedRequestCase):
    def setUp(self):
        test_campaign_protocol.CampaignProtocolTests.setUp(self)
        character_inventory.acquire_starter(self.db, "2", 1, 5, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "2")
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)

    def grant(self, user, key):
        unit = character_definitions.stock_character(self.catalog, key, db=self.db)
        inventory_fixtures.grant(self.db, user, unit)

    def lend_grace_leader(self):
        unit = character_definitions.stock_character(self.catalog, 1, db=self.db)
        unit.update(grace_num=2, grace=[grace.ability(1, 10, kind=k) for k in ("training", "xp")])
        inventory_fixtures.grant(self.db, "2", unit)
        self.post("request_equip", "2", equip_tbl_id=0, tbl_id0_id0=1, tbl_id0_sn0=0)

    def test_raid_uses_the_borrowed_leaders_experience_skill_but_preserves_points(self):
        self.lend_grace_leader()
        self.summon_raid()
        boss, = self.post("request_bigboss_list", page_no=1)["bossList"]
        ally, = self.post("request_battle_friend_list", big_boss=True)["drawList"]
        args = dict(uid=boss["uniqueID"], finder_id=boss["finderID"], lv=boss["lv"],
                    use_bp=1, helper_id=ally["param"]["friend_id"])
        seq = self.post("request_bigboss_battleSeq", **args)
        self.post("request_equip", "2", equip_tbl_id=0, tbl_id0_id0=5, tbl_id0_sn0=0)
        self.assertEqual(self.post("request_bigboss_battleSeq", **args), seq)
        self.post("request_useBp")
        clear = dict(damage=500, medal_boost_rate=1)
        result = self.post("request_bigboss_result", **clear)
        self.assertEqual((result["exp"], result["damagePoint"], result["findPoint"]), (22, 50, 10))
        self.assertEqual(self.post("request_bigboss_result", **clear), result)
        self.assertEqual(self.post("request_mypage")["user_status"]["exp"], 22)

    def test_tough_enemy_kill_applies_ally_experience_once(self):
        self.lend_grace_leader()
        args = dict(em_tough_enemy_id=1, em_difficulty=0, area_id=63001,
                    attack_rate=1.0, cam_mode=True, help_user_id=2)
        self.post("request_tough_enemy_event_start", **args)
        self.post("request_tough_enemy_useBp", useBp=1)
        self.post("request_equip", "2", equip_tbl_id=0, tbl_id0_id0=5, tbl_id0_sn0=0)
        for _ in range(2):
            self.post("request_tough_enemy_user_update", tough_enemy_id=1, difficulty=0,
                      damage=10_000, medal_log10=2, medal_boost_rate=1)
        self.assertEqual(self.post("request_mypage")["user_status"]["exp"], 11)

    def test_treasure_blade_snapshots_medals_from_lent_leader_once(self):
        from database import core
        from database.activities import Activities
        from game.player import usable_item_count
        self.grant("2", 9343)
        self.post("request_equip", "2", equip_tbl_id=0, tbl_id0_id0=9343, tbl_id0_sn0=0)
        self.post("request_tough_enemy_event_start", em_tough_enemy_id=1, em_difficulty=0,
                  area_id=63001, attack_rate=1.0, cam_mode=True, help_user_id=2)
        self.post("request_tough_enemy_useBp", useBp=1)
        self.post("request_equip", "2", equip_tbl_id=0, tbl_id0_id0=5, tbl_id0_sn0=0)
        for _ in range(2):
            self.post("request_tough_enemy_user_update", tough_enemy_id=1, difficulty=0,
                      damage=10_000, medal_log10=2, medal_boost_rate=9)
            with core.transaction(self.db, Activities) as tx:
                self.assertEqual(usable_item_count(tx, "1", 19), 240)

    def test_survival_uses_one_ally_for_the_course_but_does_not_boost_fixed_area_rewards(self):
        self.lend_grace_leader()
        row, = self.post("request_survival")["survival_data"]
        for index, area in enumerate(row["stage_data"]):
            self.post("request_survival_event_start", area_id=area, help_user_id=2,
                      cam_mode=True, del_item=int(index == 0), last_area=int(index == 2))
            if not index:
                self.post("request_equip", "2", equip_tbl_id=0, tbl_id0_id0=5, tbl_id0_sn0=0)
            self.post("request_survival_area_clear", survival_id=1, difficulty=1,
                      cam_mode=True, area_index=index, reward_id=row["em_reward_id"])
        args = dict(btlclr_json=json.dumps(dict(area_id=row["stage_data"][0])), b_survival=1, b_sugoroku=0)
        result = self.post("request_battle_clr", **args)
        self.assertEqual([r["m_num"] for r in result["survivla_get_item"]], [50, 55, 60, 1, 1])
        self.assertEqual(result["get_exp"], 11)
        self.assertEqual(self.post("request_battle_clr", **args), result)
        self.assertEqual(self.post("request_mypage")["user_status"]["exp"], 11)

    @patch("game.server_clock.unix_seconds", return_value=OPEN)
    def test_only_the_borrowed_leader_adds_recruit_bonus_after_selection(self, clock):
        self.grant("1", 148)
        self.grant("2", 149)
        self.grant("2", 175)
        self.post("request_equip", equip_tbl_id=0, tbl_id0_id0=148, tbl_id0_sn0=0)
        self.post("request_equip", "2", equip_tbl_id=0, tbl_id0_id0=149, tbl_id0_sn0=0,
                  tbl_id0_id1=175, tbl_id0_sn1=0)
        args = dict(area_id=66001, cam_mode=True)

        def preview():
            row = self.post("request_mypage_battle_start", **args)["area_param"]
            return {wave["drop_drm"] for wave in row["battle_array"]}

        self.assertEqual(preview(), {0.52})
        ally, = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        self.assertEqual(ally["param"]["equip"]["char_id"], 149)
        team = self.post("request_battle_compo", help=2, discovery=0, big_boss=False)
        self.assertEqual(team["equip_array"][5]["char_id"], 149)
        # 50% with +5% (self) and +10% (ally) gives 57% after truncation.
        with patch("game.battle_drops.secrets.randbelow", side_effect=[51, 52, 56, 57, 64]):
            seq = self.post("request_battleSeq", help_user_id=2, **args)
        self.assertEqual([len(w["drop_array"]) for w in seq["battle_sequence"]], [1, 1, 1, 0, 0])
        self.post("request_equip", "2", equip_tbl_id=0, tbl_id0_id0=5, tbl_id0_sn0=0)
        self.assertEqual(preview(), {0.57})
        self.assertEqual(self.post("request_battleSeq", help_user_id=2, **args), seq)
        self.post("request_battleSeq", help_user_id=-1, expected=400, **args)
        self.post("request_useStamina", use_stamina=-1, **args)
        result = self.post("request_battle_clr", btlclr_json=json.dumps(args))
        self.assertEqual([unit["char_id"] for unit in result["chara_array"]], [425, 425, 425])

    @patch("game.server_clock.unix_seconds", return_value=OPEN)
    def test_ally_grace_affects_materials_and_exp_only_for_the_battle_that_borrowed_it(self, clock):
        self.lend_grace_leader()
        team = self.post("request_battle_compo", help=2, discovery=0, big_boss=False)
        self.assertEqual([s["em_cnattypeid"] for s in team["equip_array"][5]["skill"][-2:]], [9, 21])
        args = dict(area_id=64001, cam_mode=True)
        for helper, drops, xp in ((2, 2, 22), (-1, 1, 20)):
            # Four materials including 魔の木 (75%, 82% with ally), then a starter.
            with patch("game.battle_drops.secrets.randbelow", side_effect=[74, 81, 82, 99, 99]):
                self.post("request_battleSeq", help_user_id=helper, **args)
            self.post("request_useStamina", use_stamina=-1, **args)
            result = self.post("request_battle_clr", btlclr_json=json.dumps(args))
            self.assertEqual((len(result["evo_item_array"]), result["get_exp"]), (drops, xp))
