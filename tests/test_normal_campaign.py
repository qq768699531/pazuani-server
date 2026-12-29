"""Shipped ordinary campaign, using the actual MySQL seed and published routes."""

import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import database.player
from game import character_definitions, character_inventory, server_clock
from tests.mysql_instance import test_db
from tests.test_simulated_routes import SignedRequestCase


class NormalCampaignTests(SignedRequestCase):
    def setUp(self):
        # Keep all seed definitions, including rarities, exactly as shipped.
        self.db = test_db(self.enterContext(tempfile.TemporaryDirectory()))
        database.player.initialize_saves(self.db)
        self.config = (b"local-cipher", b"local-signature", 63000)
        self.placeholder_defaults = False
        self.catalog = character_definitions.load(self.db)
        character_inventory.acquire_starter(self.db, "7", 0, 1, self.catalog)
        character_inventory.acquire_starter(self.db, "2", 1, 5, self.catalog)
        database.player.mark_tutorial_complete(self.db, "7")

    def request(self, action, **fields):
        return self.post("request_" + action, "7", **fields)

    def stages(self, **fields):
        return self.request("mypage_stage", cam_mode=False, adv_event_mode=False, **fields)

    def areas(self, stage):
        return self.request("mypage_area", stage_id=stage, cam_mode=False)["area_array"]

    def clear(self, area):
        self.request("useStamina", area_id=area, cam_mode=False, use_stamina=-1)
        return self.request("battle_clr", btlclr_json=json.dumps({"area_id": area}),
                            b_survival=0, b_sugoroku=0, sugoroku_id=0,
                            puzzle_mission_clear_num=0, medal_boost_rate=1)

    def materials(self):
        return {r["evo_item_id"]: r["evo_item_num"] for r in self.request("evo_item_stock")["item_array"]}

    def test_operator_schedule_cannot_shadow_an_event_settlement_area(self):
        schedule = Path("src/game/normal_campaign.json")
        first = json.loads(schedule.read_text(encoding="utf-8"))[0]
        custom = self.db.runtime / "battle_v63000.json"
        for key in (62001, 62004, 63004, 63101, 63201, 64001, 64603):
            with self.subTest(area=key):
                custom.write_text(json.dumps([dict(first, area_id=key)]), encoding="utf-8")
                self.stages(expected=400)

    def test_replaying_first_area_restocks_materials_and_recruits_the_seed_unit(self):
        self.assertEqual(self.materials(), {})
        for count in (1, 2):
            seq = self.request("battleSeq", area_id=2001, cam_mode=False, help_user_id=0)
            self.assertEqual([d["val1"] for w in seq["battle_sequence"] for d in w["drop_array"] if d["type"] != 54],
                             [21, 1001, 1011])
            clear = self.clear(2001)
            self.assertEqual(self.materials(), {1001: count, 1011: count})
            self.assertEqual([item["evolveitem_name"] for item in clear["evo_item_array"]], ["炎丸薬", "嵐丸薬"])
            unit, = clear["chara_array"]
            self.assertEqual(unit["char_id"], 21)
            param = unit["param"]
            self.assertEqual((param["em_name"], param["em_hpmini"], param["em_atmini"], param["em_remini"]),
                             ("熱血足軽", 27, 18, 12))

    def test_new_save_has_an_unlocked_ordinary_campaign(self):
        stage, = self.stages()["stage_array"]
        self.assertEqual((stage["stage_id"], stage["stage_name"], stage["adv_part_id"]), (201, "戦場へ…", 0))
        area, = self.areas(201)
        self.assertEqual((area["area_id"], area["area_consumption"]), (2001, 3))
        self.request("battleSeq", area_id=2002, cam_mode=False, help_user_id=0, expected=400)
        self.request("battleSeq", area_id=1, cam_mode=False, help_user_id=0, expected=400)
        self.assertEqual(self.request("mypage")["user_status"]["stamina"], 20)

    def test_new_generals_use_their_verified_portraits_and_unscaled_recruit_stats(self):
        # Exercise the player definitions independently of the ordinary enemy stat caps.
        schedule = json.loads(Path("src/game/normal_campaign.json").read_text(encoding="utf-8"))
        generals = {
            414: (211, "今川義元", 5, 724, 551, 192, "極楽激", "みかわしの衣LV2"),
            415: (212, "松井宗信", 4, 600, 703, 108, "鬼砕き", "鉄壁の鎖LV2"),
            416: (213, "毛利輝元", 5, 855, 440, 81, "鬼刺し", "交渉の達人LV2"),
            417: (214, "立花宗茂", 6, 1087, 882, 95, "地獄激", "鋼鉄の槍LV2"),
            418: (215, "長宗我部盛親", 4, 753, 651, 109, "神荒れ", "氷の休息LV1"),
        }
        row = next(r for r in schedule if r["area_id"] == 2091)
        drops = [dict(wave=i, slot=0, char_id=char, chance=100) for i, char in enumerate(generals, 1)]
        path = self.db.runtime / "battle_v63000.json"
        path.write_text(json.dumps([dict(row, requires=[], drops=drops)]), encoding="utf-8")
        self.request("battleSeq", area_id=2091, cam_mode=False, help_user_id=0)
        recruits = self.clear(2091)["chara_array"]
        self.assertEqual([u["char_id"] for u in recruits], list(generals))
        for unit in recruits:
            key = unit["char_id"]
            p = unit["param"]
            self.assertEqual((p["model_id"] + 1, unit["uid"]), (key, key))
            self.assertEqual((p["book_no"], p["em_name"], p["rarity_id"], p["em_hpmini"], p["em_atmini"],
                              p["em_remini"], p["em_spat"]["em_spatname"], p["em_cnat"]["em_cnatname"]),
                             generals[key])
        self.assertEqual([self.catalog[417]["param"][k]["em_cnatname"] for k in character_definitions.SKILLS[1:]],
                         ["反撃の達人LV1", "反撃の達人LV2", "反撃の達人LV3"])

    def test_generals_fight_together_and_every_slot_is_discovered_only_on_entry(self):
        campaign = json.loads(Path("src/game/normal_campaign.json").read_text(encoding="utf-8"))
        path = self.db.runtime / "battle_v63000.json"
        for area, team in ((2086, [414, 178, 73]), (2091, [416, 175, 417, 60, 60, 60])):
            row = next(r for r in campaign if r["area_id"] == area)
            path.write_text(json.dumps([dict(row, requires=[])]), encoding="utf-8")
            args = dict(area_id=area, cam_mode=False)
            preview = self.request("mypage_battle_start", **args)["area_param"]["battle_array"][-1]
            self.assertEqual((preview["em_nummini"], preview["em_nummax"]), (len(team), len(team)))
            self.assertFalse({r["param"]["em_id"] for r in self.request("dukan")["chara_array"]} & set(team))
            seq = self.request("battleSeq", **args, help_user_id=0)
            slots = seq["battle_sequence"][-1]["slot_array"]
            self.assertEqual([(u["chara_id"], u["slot"], u["boss"]) for u in slots],
                             [(key, i, i == 0) for i, key in enumerate(team)])
            discovered = {r["param"]["em_id"] for r in self.request("dukan")["chara_array"]
                          if r["find_flag"] and not r["got_flag"]}
            self.assertTrue(discovered.issuperset(team))
            if area == 2091:
                self.clear(area)

    def test_late_battle_discovery_shows_correct_generals_and_player_level_caps(self):
        campaign = json.loads(Path("src/game/normal_campaign.json").read_text(encoding="utf-8"))
        rows = [dict(row, requires=[], area_consumption=3) for row in campaign
                if row["area_id"] in (2124, 2125, 2135, 2137)]
        path = self.db.runtime / "battle_v63000.json"
        path.write_text(json.dumps(rows), encoding="utf-8")
        names = {}
        for row in rows:
            seq = self.request("battleSeq", area_id=row["area_id"], cam_mode=False, help_user_id=0)
            for wave in seq["battle_sequence"]:
                for unit in wave["slot_array"]:
                    names[unit["chara_id"]] = unit["param"]["em_name"]
        entries = {item["param"]["em_id"]: item["param"] for item in self.request("dukan")["chara_array"]
                   if item["find_flag"] and not item["got_flag"]}
        for key, number, name, stars in ((475, 431, "斎藤利三", 5), (805, 776, "氏家卜全", 4),
                                         (1008, 876, "宍戸隆家", 4), (1002, 870, "毛利元就", 5)):
            unit = entries[key]
            self.assertEqual((unit["book_no"], unit["em_name"], unit["rarity_id"]), (number, name, stars))
            self.assertEqual(names[key], name)
            self.assertLess(unit["em_maxlv"], 100)
        self.assertEqual(entries[1002]["em_hpmini"], 976)

    def test_invalid_enemy_formations_and_inconsistent_stage_bonuses_are_rejected(self):
        rows = json.loads(Path("src/game/normal_campaign.json").read_text(encoding="utf-8"))
        first, second = rows[:2]
        path = self.db.runtime / "battle_v63000.json"
        wave = first["enemies"][0]
        for companions in (None, [wave] * 6, [dict(wave, lv=11)], [dict(wave, companions=[wave])],
                           [dict(wave, source_no=29)]):
            bad = dict(first, enemies=[dict(wave, companions=companions), *first["enemies"][1:]])
            path.write_text(json.dumps([bad]), encoding="utf-8")
            self.stages(expected=400)
        for item in (True, 0, 4):
            path.write_text(json.dumps([dict(first, first_clear_item=item)]), encoding="utf-8")
            self.stages(expected=400)
        for name in ("daruma", "unknown"):
            path.write_text(json.dumps([dict(first, evening_bonus=name), second]), encoding="utf-8")
            self.stages(expected=400)

    def test_fixed_boss_stats_include_the_client_level_formula_exactly_once(self):
        campaign = json.loads(Path("src/game/normal_campaign.json").read_text(encoding="utf-8"))
        rows = [dict(row, requires=[], area_consumption=3) for row in campaign
                if row["area_id"] in (2114, 2124, 2134)]
        path = self.db.runtime / "battle_v63000.json"
        path.write_text(json.dumps(rows), encoding="utf-8")
        for area, hp, attack in ((2114, 680000, 15000), (2124, 1100000, 20000), (2134, 1600000, 28000)):
            seq = self.request("battleSeq", area_id=area, cam_mode=False, help_user_id=0)
            boss = seq["battle_sequence"][-1]["slot_array"][0]
            params = boss["param"]
            # ARM64 BattleSlot.getHp / getAt / getDf. Level adjustment and flat plus fields default to zero.
            delta = min(9999, boss["lv"] + boss.get("em_lvbalance", 0)) - 1
            self.assertEqual(params["em_hpmini"] + int(delta * params["em_hprate"]) + boss.get("em_hpplus", 0), hp)
            self.assertEqual(params["em_atmini"] + int(delta * params["em_atrate"]) + boss.get("em_atpuls", 0), attack)
            self.assertEqual(params["em_def"] + int(delta * params["em_defrate"]) + boss.get("em_defpuls", 0), 0)

    def test_parallel_story_lookup_only_reports_explicit_unlocked_eventless_area(self):
        args = dict(adv_part_id=0, area_id=2001)
        self.assertEqual(self.request("adv_part_data", **args), dict(
            advPartId=0, area_id=2001, top_event_id=0, start_event_id=0, end_event_id=0, home_event_id=0))
        for area in (1, 2002, 9999):
            self.request("adv_part_data", adv_part_id=0, area_id=area, http=404)
        self.post("request_adv_part_data", "2", **args, http=404)
        path = self.db.runtime / "battle_v63000.json"
        path.write_text("[]", encoding="utf-8")
        self.stages(expected=400)
        self.request("adv_part_data", **args, http=404)
        self.assertEqual(self.request("mypage")["user_status"]["stamina"], 20)

    def test_evening_bonus_only_credits_advertised_stages_and_follows_the_issued_sequence(self):
        campaign = json.loads(Path("src/game/normal_campaign.json").read_text(encoding="utf-8"))
        active = [dict(row, requires=[]) for row in campaign if row["area_id"] in (2001, 2015, 2016)]
        path = self.db.runtime / "battle_v63000.json"
        path.write_text(json.dumps(active), encoding="utf-8")
        hour = (server_clock.unix_seconds() // 86400 + 1) * 86400 + 11 * 3600
        money = dict(area_id=2015, cam_mode=False)
        daruma = dict(area_id=2016, cam_mode=False)
        with patch("game.server_clock.unix_seconds", return_value=hour-1):
            self.assertEqual([s["event_inf"] for s in self.stages()["stage_array"]], [None] * 3)
        with patch("game.server_clock.unix_seconds", return_value=hour+60):
            early, bonus, later = [s["event_inf"] for s in self.stages()["stage_array"]]
            self.assertIsNone(early)
            self.assertIsNone(later)
            self.assertEqual((bonus["eventtype_name"], bonus["ryorate"], bonus["last_second"]),
                             ("獲得金額倍増", 2.0, 3540))
            self.assertEqual(bonus["area_ryorate"], 1.0)  # Separate 千両箱 bonus
            preview = self.request("mypage_battle_start", **money)["area_param"]
            self.assertEqual((preview["area_ryo"], preview["area_ryorate"]), (400, 1.0))
            self.assertEqual(preview["battle_array"][-1]["drop_drm"], .33)
            issued = self.request("battleSeq", **money, help_user_id=0)["battle_sequence"]
            self.assertEqual(issued[-1]["slot_array"][0]["param"]["em_money"], 400)
            self.assertEqual(sum(s["param"]["em_money"] for w in issued for s in w["slot_array"]), 400)
        with patch("game.server_clock.unix_seconds", return_value=hour+3600):
            early, previous, bonus = [s["event_inf"] for s in self.stages()["stage_array"]]
            self.assertIsNone(early)
            self.assertIsNone(previous)
            self.assertEqual((bonus["eventtype_name"], bonus["darumarate"], bonus["last_second"]),
                             ("ドロップ率アップ", 2.0, 3600))
            self.assertEqual(self.clear(2015)["get_money"], 400)
            self.assertEqual(self.request("mypage_battle_start", **money)["area_param"]["area_ryo"], 200)
            preview = self.request("mypage_battle_start", **daruma)["area_param"]
            self.assertEqual(preview["battle_array"][0]["drop_drm"], .66)
            self.assertEqual(preview["battle_array"][1]["drop_item"], 1.0)
            with patch("game.battle_drops.secrets") as random:
                random.randbelow.return_value = 50
                seq = self.request("battleSeq", **daruma, help_user_id=0)
        with patch("game.server_clock.unix_seconds", return_value=hour+7200):
            self.assertEqual([s["event_inf"] for s in self.stages()["stage_array"]], [None] * 3)
            self.assertEqual(self.request("battleSeq", **daruma, help_user_id=0), seq)
            clear = self.clear(2016)
            self.assertEqual((clear["get_money"], len(clear["chara_array"])), (200, 1))
            self.assertEqual(clear["chara_array"][0]["char_id"], 37)
            self.assertEqual(self.materials(), {1031: 1, 1045: 1})
            preview = self.request("mypage_battle_start", **daruma)["area_param"]
            self.assertEqual(preview["battle_array"][0]["drop_drm"], .33)

    def test_four_star_generals_can_drop_silver_daruma_but_higher_rarities_do_not(self):
        campaign = json.loads(Path("src/game/normal_campaign.json").read_text(encoding="utf-8"))
        targets = {2015: (-1, 178), 2085: (-1, 415), 2088: (-1, 418),
                   2092: (-1, 176), 2096: (0, 113), 2105: (1, 71)}
        path = self.db.runtime / "battle_v63000.json"
        active = [dict(row, requires=[], area_consumption=3) for row in campaign if row["area_id"] in targets]
        path.write_text(json.dumps(active), encoding="utf-8")
        for area, (position, char) in targets.items():
            with patch("game.battle_drops.secrets") as random:
                random.randbelow.return_value = 0
                seq = self.request("battleSeq", area_id=area, cam_mode=False, help_user_id=0)
            wave = seq["battle_sequence"][position]
            drop, = (d for d in wave["drop_array"] if d["type"] != 54)
            self.assertEqual((wave["slot_array"][0]["chara_id"], drop["val1"], drop["type"]),
                             (char, char, 1 if area == 2096 else 2))

    def test_full_ordinary_route_unlocks_in_order_and_uses_campaign_enemies(self):
        # FC2 lists 35 chapters. The double third area in chapter 33 is a numbering typo.
        lengths = [3]*7 + [5]*15 + [3]*8 + [4, 3, 4, 3, 3]
        samples = {
            2001: ("初めての戦場", 3, 3, 22, 1),
            2003: ("国盗りの誓", 5, 5, 81, 3),
            2020: ("3人の坊主", 5, 3, 85, 20),
            2026: ("風林火山", 7, 5, 142, 27),
            2056: ("越後の氷龍", 8, 7, 149, 47),
            2061: ("独眼竜", 8, 7, 156, 50),
            2081: ("魔王の楼閣", 20, 10, 164, 80),
            2085: ("「桶狭間」今川旗本部隊", 15, 7, 415, 87),
            2086: ("桶狭間の戦い", 20, 10, 414, 90),
            2091: ("敗戦の将", 20, 10, 416, 93),
            2096: ("関ヶ原の覇者", 22, 10, 179, 95),
            2114: ("忠義の備中守", 23, 10, 539, 95),
            2137: ("戦国一の知将", 30, 10, 1002, 100),
        }
        stats = {2111: (680000, None), 2112: (300000, None), 2113: (400000, None),
                 2114: (680000, None), 2124: (None, 20000), 2128: (870000, None),
                 2134: (1600000, 28000), 2136: (570000, None), 2137: (1550000, None)}
        rewards = {2081: (10000, None), 2096: (21000, None), 2108: (22000, None), 2117: (21000, None),
                   2135: (8000, 1800), 2136: (18000, 3000), 2137: (29000, 4300)}
        # A new account, real stamina regeneration, no direct edits to unlock flags.
        midnight = (server_clock.unix_seconds() // 86400 + 1) * 86400
        area_id = 2000
        waves = 0
        for stage_id, length in enumerate(lengths, 201):
            stage = self.stages()["stage_array"][-1]
            self.assertEqual((stage["stage_id"], stage["clr_flag"]), (stage_id, 0))
            for index in range(length):
                area_id += 1
                with patch("game.server_clock.unix_seconds", return_value=midnight + (area_id-2001)*86400):
                    area = self.areas(stage_id)[-1]
                    self.assertEqual((area["area_id"], area["new_flag"]), (area_id, 1))
                    args = dict(area_id=area_id, cam_mode=False)
                    if index == 0:
                        self.request("battleSeq", area_id=area_id+1, cam_mode=False, help_user_id=0, expected=400)
                    preview = self.request("mypage_battle_start", **args)["area_param"]
                    event = self.request("adv_part_data", adv_part_id=stage["adv_part_id"], area_id=area_id)
                    self.assertEqual((event["area_id"], event["start_event_id"]), (area_id, 0))
                    with patch("game.battle_drops.secrets") as random:
                        random.randbelow.return_value = 0 if area_id in (2001, 2020, 2027, 2032) else 99
                        seq = self.request("battleSeq", **args, help_user_id=0)
                    battles = seq["battle_sequence"]
                    waves += len(battles)
                    self.assertEqual((len(battles), len(preview["battle_array"])),
                                     (area["num_battle"], area["num_battle"]))
                    for wave, info in zip(battles, preview["battle_array"]):
                        units = wave["slot_array"]
                        self.assertEqual((units[0]["chara_id"], len(units)), (info["target_id"], info["em_nummax"]))
                        self.assertEqual([u["slot"] for u in units], list(range(len(units))))
                        self.assertTrue(all(u["param"]["em_hpnow"] > 0 and u["em_startcnt"] > 0 for u in units))
                    self.assertEqual([(i, d["slot"]) for i, wave in enumerate(battles)
                                      for d in wave["drop_array"] if d["type"] == 54],
                                     [(len(battles) - 1, 0)])
                    boss = battles[-1]["slot_array"][0]
                    self.assertTrue(boss["boss"])
                    if area_id in samples:
                        self.assertEqual((area["area_name"], area["area_consumption"], len(battles),
                                          boss["chara_id"], boss["lv"]), samples[area_id])
                    if area_id in stats:
                        hp, attack = stats[area_id]
                        if hp:
                            self.assertEqual(boss["param"]["em_hpnow"], hp)
                        if attack:
                            self.assertEqual(boss["param"]["em_atmini"], attack)
                    if area_id in (2020, 2027, 2032):
                        recruits = [d for wave in battles for d in wave["drop_array"] if d["type"] != 54 and d["val2"] == 1]
                        self.assertEqual([(d["val1"], d["type"]) for d in recruits], {
                            2020: [(83, 2), (87, 2), (91, 2)], 2027: [(67, 2)], 2032: [(71, 2)]}[area_id])
                    clear = self.clear(area_id)
                    if area_id in (2086, 2124, 2127, 2131, 2134, 2137):
                        self.assertEqual(clear["stage_clr_bonus"]["icon_id"], 47 if area_id == 2086 else 48)
                    else:
                        self.assertIsNone(clear["stage_clr_bonus"])
                    self.assertGreater(clear["get_exp"], 0)
                    self.assertGreater(clear["get_money"], 0)
                    if area_id in rewards:
                        money, xp = rewards[area_id]
                        self.assertEqual(clear["get_money"], money)
                        if xp:
                            self.assertEqual(clear["get_exp"], xp)
        self.assertEqual((area_id, waves), (2137, 880))
        self.assertEqual([stage["clr_flag"] for stage in self.stages()["stage_array"]], [1]*35)
        self.assertEqual(set(self.materials()), {base + n for base in range(1000, 1050, 10) for n in range(1, 8)})
