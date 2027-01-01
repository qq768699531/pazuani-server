import json
from unittest.mock import Mock, patch

from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase
from game import battle_drops, puzzle_rules, special_hunts
from tools.character_data.skill_effect_fit import estimate


class SpecialHunts(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    def test_hunts(self):
        from database import core
        from database.commander import CommanderTransaction
        from game import commander_state, numeric_rules
        from game.domain.experience import ExperienceCurve
        curve = ExperienceCurve(**numeric_rules.load_commander_progression(self.db)["experience_formula"])
        with core.transaction(self.db, CommanderTransaction) as tx:
            commander_state.edit_progress(tx, "1", dict(experience=str(curve.threshold(923)),
                                                        stamina=295, bp=3), {"experience", "stamina", "bp"})
        areas = self.post("request_mypage_area", stage_id=661, cam_mode=True)["area_array"]
        self.assertEqual([a["area_id"] for a in areas], list(range(66101, 66107)))
        for area, char, race, icon in [(66101, 1748, 1, 1), (66102, 2881, 1, 1),
                                       (66103, 5071, 21, 183), (66104, 5004, 20, 1),
                                       (66105, 21, 1, 66), (66106, 21, 1, 54)]:
            args = dict(area_id=area, cam_mode=True)
            with patch("game.battle_drops.secrets.randbelow", return_value=0):
                self.post("request_mypage_battle_start", **args)
                seq = self.post("request_battleSeq", help_user_id=-1, **args)
            wave = seq["battle_sequence"][0]
            self.assertEqual(wave["slot_array"][0]["chara_id"], char)
            self.assertEqual(wave["slot_array"][0]["param"]["em_race"], race)
            self.assertEqual(wave["drop_array"][0]["type"], icon)
            self.post("request_useStamina", use_stamina=10, **args)
            self.post("request_battle_clr", btlclr_json=json.dumps(args))
            self.post("request_battle_clr", btlclr_json=json.dumps(args), expected=400)

    def test_same_roll_changes_only_the_matching_encounter(self):
        for area, roll, before, after, label in (
            (66101, 5900, 1748, 1749, "銅星たぬき除け提灯LV3"),
            (66101, 5700, 1748, 1749, "銀星たぬき寄せ鐘LV3"),
            (66102, 8900, 2882, 2883, "金太鼓寄せ鈴LV3"),
            (66103, 2050, 5072, 5071, "憧れのシショウ＋"),
            (66105, 4100, 29, 25, "氷＋との出会いLV4"),
            (66105, 2100, 25, 21, "炎＋の出会いLV2"),
            (66105, 7900, 33, 37, "魔＋の出会いLV2"),
        ):
            rates = {}
            puzzle_rules._hunt_bonus(rates, 40, dict(em_cnatname=label))
            self.assertEqual(special_hunts.choose(area, roll, {}), before)
            self.assertEqual(special_hunts.choose(area, roll, rates), after)
            self.assertEqual(special_hunts.choose(66106, roll, rates), special_hunts.choose(66106, roll, {}))

    def test_effects(self):
        rates = {}
        for index, name in [(21, "討伐の達人LV3"), (80, "あに玉集めの達人LV3"),
                            (81, "あに玉集めの名人LV2"), (40, "氷＋との出会いLV4")]:
            puzzle_rules._hunt_bonus(rates, index, dict(em_cnatname=name))
        self.assertEqual(rates, dict(ticket=13000, orb=13000, orb_count=2, plus氷=40))
        tx = Mock()
        tx.snapshot.return_value = {"1.0": 64, "2.0": 31, "3.0": 32}
        row = special_hunts.row(66106, self.catalog)
        for bonuses, expected in [({}, [[], [], []]), (rates, [[(54, 1)], [(183, 3)], []])]:
            seq = {"battle_sequence": [{"drop_array": []} for _ in range(3)]}
            battle_drops.prepare(tx, "1", battle_drops.apply_rates(row, bonuses), seq, self.catalog, rates=bonuses)
            self.assertEqual([[(d["type"], d.get("val2", 1)) for d in wave["drop_array"]]
                              for wave in seq["battle_sequence"]], expected)
        self.assertEqual(estimate(20, "梨汁ブシャーLV3", "梨族への攻撃"), dict(ci=20, cf=1.15))
