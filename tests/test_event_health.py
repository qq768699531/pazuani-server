"""HP displayed by Android 6.3.0 for a server-selected encounter."""

from unittest.mock import patch

from game import server_clock
from tests import test_survival_pending
from tests.test_simulated_routes import SignedRequestCase


class EventHealth(SignedRequestCase):
    setUp = test_survival_pending.SurvivalPending.setUp

    def assert_health(self, sequence, expected, current=None):
        slot, = sequence["battle_sequence"][0]["slot_array"]
        param = slot["param"]
        # ARM64 BattleSlot.getHp (0x6D7904). The HUD does not use em_hpmax.
        level = min(9999, slot["lv"] + slot["em_lvbalance"])
        maximum = param["em_hpmini"] + slot["em_hpplus"] + int((level - 1) * param["em_hprate"])
        self.assertEqual((param["em_hpnow"], maximum), (expected if current is None else current, expected))

    def test_level_three_raid_agrees_with_ready(self):
        now = server_clock.unix_seconds()
        with patch("game.server_clock.unix_seconds") as clock:
            for _ in range(3):
                clock.return_value = now
                self.post("request_bigboss_top")
                self.summon_raid()
                boss, = self.post("request_bigboss_list", page_no=1)["bossList"]
                now = boss["escapeTime"] + 1
            target = dict(uid=boss["uniqueID"], finder_id=boss["finderID"], lv=boss["lv"])
            ready = self.post("request_bigboss_ready", **target)
            ally, = self.post("request_battle_friend_list", big_boss=True)["drawList"]
            start = self.post("request_bigboss_battleSeq", **target, helper_id=ally["param"]["friend_id"],
                              use_bp=ready["bpRates"][1]["point"])
            self.assert_health(start["seq"], ready["bossParam"]["hp"])
            self.post("request_useBp")
            self.post("request_bigboss_result", damage=73, medal_boost_rate=1.0)
            again = self.post("request_bigboss_ready", **target)
            self.assertEqual(again["bossParam"]["hp"], ready["bossParam"]["hp"] - 73)
            ally, = self.post("request_battle_friend_list", big_boss=True)["drawList"]
            retry = self.post("request_bigboss_battleSeq", **target, helper_id=ally["param"]["friend_id"],
                              use_bp=again["bpRates"][0]["point"])
            self.assert_health(retry["seq"], ready["bossParam"]["hpMax"], again["bossParam"]["hp"])

    def test_tough_retry_keeps_original_maximum(self):
        top = self.post("request_tough_enemy")
        target = dict(tough_enemy_id=top["tough_enemy_id"], difficulty=3)
        for remaining, damage in ((10**16, 159), (10**16 - 159, 0), (10**16 - 159, 10**16 - 159)):
            ready = self.post("request_tough_enemy_ready", **target, area_id=63004)
            info = ready["m_toughEnemyInfo"]
            self.assertEqual((info["m_hp"], info["m_hpMax"]), (remaining, 10**16))
            self.post("request_battle_friend_list", big_boss=False)
            start = self.post("request_tough_enemy_event_start", area_id=63004,
                              help_user_id=-1, cam_mode=True,
                              attack_rate=ready["m_bpRates"][0]["m_atkRate"],
                              em_tough_enemy_id=top["tough_enemy_id"], em_difficulty=3)
            slot, = start["m_battle_sequence"]["battle_sequence"][0]["slot_array"]
            self.assertEqual(slot["chara_id"], 100138)
            self.assertEqual(slot["em_startcnt"], 6)
            self.assertEqual(slot["param"]["model_id"], info["m_modelID"])
            self.assert_health(start["m_battle_sequence"], 10**16, remaining)
            self.assertEqual(start["m_user_data"]["m_course_data"][3]["m_now_hp"], remaining)
            self.post("request_tough_enemy_useBp", useBp=1)
            self.post("request_tough_enemy_user_update", **target, damage=damage, medal_boost_rate=1.0)
        ready = self.post("request_tough_enemy_ready", **target, area_id=63004)
        self.assertEqual(ready["m_toughEnemyInfo"]["m_hp"], 10**16)
        self.assertEqual(self.post("request_tough_enemy")["tough_enemy_data"][3]["reward_data"][0]["em_killcnt"], 2)

    def test_intermediate_tough_enemy_agrees_with_ready(self):
        top = self.post("request_tough_enemy")
        self.assertEqual([(row["em_difficulty"], row["area_name"], row["em_area_id"])
                          for row in top["tough_enemy_data"]],
                         [(0, "初級", 63001), (1, "中級", 63002), (2, "上級", 63003), (3, "超級", 63004)])
        row = top["tough_enemy_data"][1]
        ready = self.post("request_tough_enemy_ready", tough_enemy_id=top["tough_enemy_id"],
                          difficulty=row["em_difficulty"], area_id=row["em_area_id"])
        ally, = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        start = self.post("request_tough_enemy_event_start", area_id=row["em_area_id"],
                          help_user_id=ally["param"]["friend_id"], cam_mode=True,
                          attack_rate=ready["m_bpRates"][0]["m_atkRate"],
                          em_tough_enemy_id=top["tough_enemy_id"], em_difficulty=row["em_difficulty"])
        self.assertEqual([(course["m_difficulty"], course["m_now_hp"])
                          for course in start["m_user_data"]["m_course_data"]],
                         [(0, 10**4), (1, 10**8), (2, 10**12), (3, 10**16)])
        self.assertEqual((ready["m_toughEnemyInfo"]["m_lv"], ready["m_toughEnemyInfo"]["m_hp"]), (2, 10**8))
        self.assert_health(start["m_battle_sequence"], ready["m_toughEnemyInfo"]["m_hp"])

    def test_survival_second_area_keeps_its_configured_hp(self):
        row = test_survival_pending.SurvivalPending.checkpoint(self)
        request = dict(self.start, area_id=row["stage_data"][1], del_item=0)
        start = self.post("request_survival_event_start", **request)
        self.assert_health(start["m_battle_sequence"], 200)
