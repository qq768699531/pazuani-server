"""Signed ordinary battle with independently configured enemy positions."""

import json
from unittest.mock import patch

import database.player
from tests.test_simulated_routes import SignedRequestCase


class EnemyDropSlots(SignedRequestCase):
    def test_companions_roll_independently_and_share_the_wave_preview(self):
        self.placeholder_defaults = False
        database.player.mark_tutorial_complete(self.db, "1")
        row = dict(stage_id=12, stage_name="Stage", adv_part_id=0, area_id=17, area_name="First",
                   requires=[], area_consumption=4, money=93, exp=21, bg_id=3, bgm_id=1,
                   boss_bgm_id=2, game_time=60,
                   enemies=[dict(chara_id=73, lv=2, companions=[dict(chara_id=89, lv=2),
                                                                dict(chara_id=73, lv=2)])],
                   drops=[dict(wave=1, slot=0, char_id=73, chance=50),
                          dict(wave=1, slot=1, char_id=89, chance=50),
                          dict(wave=1, slot=2, material_id=1001, chance=100)])
        (self.db.runtime / "battle_v63000.json").write_text(json.dumps([row]), encoding="utf-8")
        args = dict(cam_mode=False, area_id=17)
        preview, = self.post("request_mypage_battle_start", **args)["area_param"]["battle_array"]
        self.assertEqual((preview["drop_drm"], preview["drop_item"]), (0.75, 1.0))
        with patch("game.battle_drops.secrets.randbelow", side_effect=[50, 49, 99]):
            seq = self.post("request_battleSeq", **args, help_user_id=0)
            self.assertEqual(self.post("request_battleSeq", **args, help_user_id=0), seq)
        wave, = seq["battle_sequence"]
        self.assertEqual([(s["param"]["em_money"], s["param"]["em_exp"]) for s in wave["slot_array"]],
                         [(93, 21), (0, 0), (0, 0)])
        self.assertEqual([(d["slot"], d["val1"]) for d in wave["drop_array"] if d["type"] != 54],
                         [(1, 89), (2, 1001)])
        self.assertEqual(wave["drop_array"][-1], dict(type=54, slot=0))
        self.post("request_useStamina", **args, use_stamina=-1)
        clear = dict(btlclr_json='{"area_id":17}', b_survival=0, b_sugoroku=0)
        result = self.post("request_battle_clr", **clear)
        self.assertEqual([c["char_id"] for c in result["chara_array"]], [89])
        self.assertEqual(len(result["evo_item_array"]), 1)
        self.post("request_battle_clr", **clear, expected=400)
        item, = self.post("request_evo_item_stock")["item_array"]
        self.assertEqual((item["evo_item_id"], item["evo_item_num"]), (1001, 1))
