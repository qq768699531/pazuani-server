"""Power-up bonus behavior through signed v63000 requests."""
from database.activities import Activities
import json
from unittest.mock import patch

from tests import definition_fixtures, inventory_fixtures
from database import core
from database import definitions
from game import character_definitions, server_clock, wallet
from tests import test_campaign_protocol
from tests.test_simulated_routes import SignedRequestCase
from tests.test_weekday_battles import MONDAY


class SynthesisBonusTests(SignedRequestCase):
    setUp = test_campaign_protocol.CampaignProtocolTests.setUp

    def feed(self, *serials, **options):
        body = dict(char_id=1, serial_no=0, material=[
            dict(char_id=21, serial_no=serial) for serial in serials])
        return self.post("request_synth", synth_json=json.dumps(body), **options)

    def test_one_big_success_roll_for_the_whole_batch_after_matching_attribute(self):
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", money=1000)
        for serial in range(6):
            material = character_definitions.stock_character(self.catalog, 21, serial, db=self.db)
            inventory_fixtures.grant(self.db, "1", material)
        before = self.post("request_mypage")["user_status"]["ryo"]
        with patch("game.character_synthesis.randbelow", return_value=9) as roll:
            result = self.feed(0, 1, 2, 3, 4)
        # 5 matching soldiers provide 750 exp before the single 1.5x bonus.
        self.assertEqual((result["bonus_id"], result["new_param"]["exp"]), (1, 1125))
        roll.assert_called_once_with(100)
        self.assertEqual(result["new_ryo"], before - 500)
        self.feed(0, 1, 2, 3, 4, expected=400)
        self.assertEqual(self.post("request_mypage")["user_status"]["ryo"], before - 500)
        with patch("game.character_synthesis.randbelow", return_value=10):
            normal = self.feed(5)
        self.assertEqual((normal["bonus_id"], normal["new_param"]["exp"]), (0, 1275))
        stock, = self.post("request_stock", session_id="resumed")["stock_array"]
        self.assertEqual(stock["exp"], 1275)

    @patch("game.server_clock.unix_seconds", return_value=MONDAY + 86400)
    def test_sale_rounds_up_once_per_batch_and_expiry_restores_full_price(self, clock):
        rules = definitions.read_rules(self.db, "character_synthesis_rules")
        rules["powerup_money_per_material"] = 101
        definition_fixtures.save_rules(self.db, "character_synthesis_rules", rules)
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "weekday.cycle", server_clock.week_end())
            tx.put("1", "weekday.wins", 3)
            wallet.change(tx, "1", money=1000)
        for serial in range(4):
            unit = character_definitions.stock_character(self.catalog, 21, serial, db=self.db)
            inventory_fixtures.grant(self.db, "1", unit)
        before = self.post("request_mypage")["user_status"]["ryo"]
        with patch("game.character_synthesis.randbelow", return_value=99):
            result = self.feed(0, 1, 2)
            self.assertEqual((result["new_ryo"], result["new_param"]["exp"]), (before - 152, 450))
            clock.return_value += 172800
            self.assertFalse(self.post("request_syn_cam")["enableFlag"])
            full_price = self.feed(3)
            # 450 经验达到 4 级，单张 101 × 1.75 截断为 176。
            self.assertEqual(full_price["new_ryo"], before - 152 - 176)
