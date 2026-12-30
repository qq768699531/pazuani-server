import tempfile
import unittest

from tests import inventory_fixtures
from tests.mysql_instance import test_db
from game import character_definitions
from client import character_formation_protocol as protocol
from game import character_inventory as inventory
from . import fixtures


class FormationProtocolTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = test_db(self.directory.name)
        fixtures.create_saves(self.db, [("a", 7), ("b", 7)])
        unit = character_definitions.stock_character(character_definitions.load(self.db), 7, 2, db=self.db)
        inventory_fixtures.grant(self.db, "a", unit)
        inventory_fixtures.save_formation(
            self.db, "a", 0, [{"tblId": 0, "slotList": [{"id": 7, "sn": 2}]}]
        )

    def test_partial_update_preserves_selection_and_writes_empty_slot(self):
        payload = {
            "user_id": "a", "session_id": "s", "device_id": "d",
            "tbl_id0_id0": 7, "tbl_id0_sn0": 2,
            "tbl_id0_id1": -1, "tbl_id0_sn1": 0,
            "tbl_id3_id0": -1, "tbl_id3_sn0": 0,
        }
        selected, tables = protocol.decode(payload)
        self.assertIsNone(selected)
        self.assertEqual(tables, [
            {"tblId": 0, "slotList": [{"id": 7, "sn": 2}, None]},
            {"tblId": 3, "slotList": [None]},
        ])
        self.assertTrue(inventory_fixtures.save_formation(self.db, "a", selected, tables))
        equip = inventory.equip_data(self.db, "a")["equipData"]
        self.assertEqual(equip["equip_tbl_id"], 0)
        self.assertEqual(equip["tbl_list"][0]["charaList"][1]["char_id"], -1)
        self.assertEqual(equip["tbl_list"][1]["tbl_id"], 3)
        self.assertEqual([slot["char_id"] for slot in equip["tbl_list"][1]["charaList"]], [-1] * 5)
        selected, tables = protocol.decode({"equip_tbl_id": 3})
        inventory_fixtures.save_formation(self.db, "a", selected, tables)
        self.assertEqual(inventory.equip_data(self.db, "a")["equipData"]["equip_tbl_id"], 3)

    def test_missing_selection_requires_initialized_profile(self):
        self.assertEqual(protocol.decode({}), (None, []))
        with self.assertRaises(LookupError):
            inventory_fixtures.save_formation(self.db, "b", *protocol.decode({}))
        self.assertIsNone(inventory_fixtures.save_formation(self.db, "missing", *protocol.decode({})))

    def test_rejects_malformed_and_ambiguous_fields(self):
        for payload in (
            {"equip_tbl_id": -1}, {"equip_tbl_id": True},
            {"tbl_id0_id0": 7}, {"tbl_id0_id1": 7, "tbl_id0_sn1": 2},
            {"tbl_id00_id0": 7, "tbl_id00_sn0": 2},
            {"tbl_id0_id0": -1, "tbl_id0_sn0": -1},
            {"tbl_id0_id0": 7, "tbl_id0_sn0": True},
            {"tbl_id2147483648_id0": 7}, {"tbl_id0_id99999999999": 7},
            {"unexpected": 1},
        ):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                protocol.decode(payload)

    def test_decoded_unowned_character_rolls_back(self):
        before = inventory.equip_data(self.db, "a")
        selected, tables = protocol.decode({
            "equip_tbl_id": 1, "tbl_id1_id0": 9, "tbl_id1_sn0": 1,
        })
        with self.assertRaises(LookupError):
            inventory_fixtures.save_formation(self.db, "a", selected, tables)
        self.assertEqual(inventory.equip_data(self.db, "a"), before)


if __name__ == "__main__":
    unittest.main()
