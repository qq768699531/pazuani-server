import unittest

from . import test_simulated_routes


class SpecialActorTests(unittest.TestCase):
    setUp = test_simulated_routes.SimulationTests.setUp
    post = test_simulated_routes.SimulationTests.post

    def test_scene_pairs_and_simultaneous_characters(self):
        result = self.post("request_chara_name_model_id_list",
                           chara_id_list="[6034,32001,3718,32007,32009,32012,32010,32013,32011,32014]")
        self.assertEqual(result["modelIdList"],
                         [4168, 4168, 4713, 304713, 4915, 304706, 4916, 304707, 4917, 304708])
        self.assertEqual(result["nameList"][:4], ["チビ村正"]*2 + ["お祓い・後鳥羽尊成"]*2)
        self.assertEqual(result["rarityList"], [3, 3, 6, 6, 0, 3, 0, 4, 0, 5])
        self.assertNotIn(32009, self.catalog)
