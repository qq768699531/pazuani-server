import unittest
from unittest import mock

from tests import inventory_fixtures, player_fixtures
from game import character_definitions
from game import character_inventory
import database.activities
import database.player
import database.restaurant
import database.character
from game import numeric_rules
from game import player_progress
from . import test_simulated_routes


class BattleCompositionTests(unittest.TestCase):
    setUp = test_simulated_routes.SimulationTests.setUp
    post = test_simulated_routes.SimulationTests.post

    def test_active_slots_levels_and_optional_helper(self):
        unit = character_definitions.stock_character(self.catalog, 89, 7, db=self.db)
        inventory_fixtures.grant(self.db, "1", unit)
        inventory_fixtures.save_formation(self.db, "1", 2, [
            {"tblId": 2, "slotList": [{"id": 89, "sn": 7}, None, {"id": 41, "sn": 0}]}])
        rules = numeric_rules.load_commander_progression(self.db)
        curve = player_progress.CommanderExperienceCurve(**rules["experience_formula"])
        with database.activities.transaction(self.db) as tx:
            tx.save_commander_experience("1", curve.threshold(4))
            tx.save_commander_experience("2", curve.threshold(8))
        fields = dict(help=2, discovery=41, big_boss=False)
        tutorial = self.post("request_battle_compo", **fields)
        self.assertEqual(tutorial["user_level"], 4)
        self.assertEqual(tutorial["help_user_level"], 0)
        slots = tutorial["equip_array"]
        self.assertEqual([unit["char_id"] for unit in slots], [89, -1, 41, -1, -1])
        self.assertEqual(slots[0]["serial_no"], 7)
        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.post("request_battle_compo", **fields, http=409)
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        for boss in (False, True):
            fields["big_boss"] = boss
            solo = self.post("request_battle_compo", **dict(fields, help=0))
            # GamePause.Init indexes the helper even for solo play. The tutorial
            # builds that slot on the client, all other modes need it on the wire.
            self.assertEqual(len(solo["equip_array"]), 6)
            self.assertEqual(solo, dict(tutorial, equip_array=[*slots, slots[1]]))
            with (mock.patch.object(database.restaurant, "connect", wraps=database.restaurant.connect) as lease,
                  mock.patch.object(database.character, "connect", side_effect=AssertionError("nested lease")),
                  mock.patch.object(database.player, "connect", side_effect=AssertionError("player lease"))):
                data = self.post("request_battle_compo", **fields)
                lease.assert_called_once_with(self.db)
            self.assertEqual(data["equip_array"][:5], slots)
            self.assertEqual(data["equip_array"][5]["char_id"], 73)
            self.assertEqual(data["help_user_level"], 8)

    def test_requires_real_formation_and_definitions(self):
        fields = dict(help=0, discovery=0, big_boss=False)
        with mock.patch.object(character_inventory, "equip_data_in_transaction", return_value=None):
            self.post("request_battle_compo", **fields, http=409)
        self.catalog = None
        self.post("request_battle_compo", **fields, http=503)
