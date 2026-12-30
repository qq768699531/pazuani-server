"""Ordinary first-clear bonuses, using signed requests and an isolated schedule."""

from game.player import usable_item_count
from tests import player_fixtures
from database import core
from database import activities
from game import wallet
from tests import fixtures
from tests.test_simulated_routes import SignedRequestCase


class StageRewards(SignedRequestCase):
    start = dict(cam_mode=False, area_id=17)
    clear = dict(btlclr_json='{"area_id":17,"stage_clr_bonus":{"type":3,"icon_id":49,"num":99}}',
                 b_survival=0, b_sugoroku=0, sugoroku_id=0, puzzle_mission_clear_num=0,
                 medal_boost_rate=1.0)

    def setUp(self):
        super().setUp()
        player_fixtures.mark_tutorial_complete(self.db, "1")

    def configure(self, item):
        row = dict(stage_id=12, stage_name="Stage", adv_part_id=0, area_id=17, area_name="First",
                   requires=[], area_consumption=4, money=93, exp=21, bg_id=3, bgm_id=1,
                   boss_bgm_id=2, game_time=60, enemies=[dict(chara_id=73, lv=2)], drops=[],
                   first_clear_item=item)
        fixtures.publish_campaign(self.db, [row])

    def enter(self):
        self.post("request_battleSeq", **self.start, help_user_id=0)
        self.post("request_useStamina", **self.start, use_stamina=-1)

    def count(self, item):
        with core.transaction(self.db, activities.Activities) as tx:
            return usable_item_count(tx, "1", item)

    def test_only_first_win_grants_the_pinned_item_and_expansion_can_be_consumed(self):
        self.configure(2)
        self.enter()
        self.configure(3)
        self.assertEqual(self.count(2), 0)
        result = self.post("request_battle_clr", **self.clear)
        self.assertEqual(result["stage_clr_bonus"], dict(type=3, icon_id=47, attribute=0, name="拠点拡張", num=1))
        self.assertEqual(result["get_item_array"], [])
        self.post("request_battle_clr", **self.clear, expected=400)
        self.enter()
        self.assertIsNone(self.post("request_battle_clr", **self.clear)["stage_clr_bonus"])
        self.assertEqual((self.count(2), self.count(3)), (1, 0))
        self.post("request_use_item", item_id=2, num=1)
        self.assertEqual(self.post("request_mypage")["user_status"]["storage"], 105)
        self.assertEqual(self.count(2), 0)

    def test_ticket_goes_into_existing_rare_gacha_inventory(self):
        fixtures.open_pool(self.db, "rare", [73])
        self.configure(3)
        self.enter()
        result = self.post("request_battle_clr", **self.clear)
        self.assertEqual(result["stage_clr_bonus"], dict(type=3, icon_id=48, attribute=0, name="召集令状", num=1))
        self.assertEqual(self.post("request_gacha_param2")["rare"]["num"], 1)
        self.post("request_friend_gacha", gacha_id=3, use_item=1, num=1, app_time=-1)
        self.assertEqual(self.count(3), 0)

    def test_item_overflow_rolls_back_and_same_paid_battle_can_settle_after_freeing_room(self):
        self.configure(2)
        self.enter()
        with core.transaction(self.db, activities.Activities) as tx:
            player_fixtures.grant_item(tx, "1", 2, "fixture", 2**31-1, 1)
        before = wallet.balance(self.db, "1")
        self.post("request_battle_clr", **self.clear, expected=400)
        self.assertEqual(wallet.balance(self.db, "1"), before)
        self.post("request_use_item", item_id=2, num=1)
        result = self.post("request_battle_clr", **self.clear)
        self.assertEqual(result["clr_num"], 1)
        self.assertEqual(result["stage_clr_bonus"]["num"], 1)
        self.assertEqual(self.count(2), 2**31-1)

    def test_reject_unapproved_or_non_integer_first_clear_items(self):
        for item in (4, 99999, True, 2.0, "2", None):
            with self.subTest(item=item):
                self.configure(item)
                self.post("request_battleSeq", **self.start, help_user_id=0, expected=400)
