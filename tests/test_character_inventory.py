import copy
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from tests.fixtures import trace_sql
from database.core import StorageConflict, connect
from tests.mysql_instance import test_db
from game import character_inventory as inventory
import database
import database.character
from game import character_collection
from game import tutorial_fixture
from . import fixtures


def formation_equipment(character):
    transaction = mock.Mock()
    transaction.save_exists.return_value = True
    transaction.selected_formation.return_value = (7,)
    transaction.formation_data.return_value = [
        (3, None, None, None, None),
        (7, 0, None, None, None),
        (7, 4, 41, 9, copy.deepcopy(character)),
    ]
    with mock.patch.object(database.character, "character_inventory_transaction") as context:
        context.return_value.__enter__.return_value = transaction
        return inventory.equip_data(mock.sentinel.db, "private-user")


class FormationValidationTests(unittest.TestCase):
    def _assert_invalid_character(self, field, value, actual, missing):
        character = CharacterInventoryTests.character(41, 9)
        parent = character["param"] if field.startswith("param.") else character
        key = field.split(".")[-1]
        if value is missing:
            del parent[key]
        else:
            parent[key] = value
        before = copy.deepcopy(character)
        with mock.patch.object(database.character, "character_inventory_transaction") as context:
            with self.assertRaisesRegex(ValueError, "invalid character instance"):
                inventory.grant(mock.sentinel.db, "private-user", character)
            context.assert_not_called()
        with self.assertRaises(inventory.FormationUnavailable) as caught:
            formation_equipment(character)
        error = caught.exception
        self.assertEqual(error.reason, "formation_character_not_cloneable")
        details = error.diagnostics
        self.assertEqual((details["selected_table_id"], details["table_id"],
                          details["slot_position"], details["char_id"], details["serial_no"]),
                         (7, 7, 4, 41, 9))
        issue = next(issue for issue in details["issues"] if issue["field"] == field)
        self.assertEqual(issue["actual"], actual)
        self.assertEqual(issue["expected"], "string" if field == "param.em_name" else "object")
        self.assertEqual(issue["source_path"], "character_instance." + field)
        self.assertEqual(issue["response_path"],
                         "equipData.tbl_list[1].charaList[4]." + field)
        self.assertEqual(character, before)

    def test_missing_null_and_wrong_types_are_rejected_on_write_and_located_on_read(self):
        missing = object()
        fields = ("param", "awake_param", "param.em_name",
                  "param.em_spat", "param.em_cnat", "param.em_cnat2")
        for field in fields:
            invalid_values = [(missing, "missing"), (None, "null"), ([], "array"),
                              (42, "integer"), (False, "boolean")]
            if field == "param.em_name":
                invalid_values.append(({}, "object"))
            else:
                invalid_values.append(("private-value", "string"))
            for value, actual in invalid_values:
                with self.subTest(field=field, actual=actual):
                    self._assert_invalid_character(field, value, actual, missing)

    def test_all_independent_failures_and_nonobject_instances_are_diagnosed(self):
        character = CharacterInventoryTests.character(41, 9)
        character["param"] = {"em_id": 41}
        del character["awake_param"]
        with self.assertRaises(inventory.FormationUnavailable) as caught:
            formation_equipment(character)
        self.assertEqual([issue["field"] for issue in caught.exception.diagnostics["issues"]],
                         ["param.em_name", "param.em_spat", "param.em_cnat", "param.em_cnat2", "awake_param"])
        legacy = tutorial_fixture.build_tutorial_battle(41)["friendChara"]
        legacy.update({"serial_no": 0, "exp": 0})
        with self.assertRaises(inventory.FormationUnavailable) as caught:
            formation_equipment(legacy)
        self.assertEqual([issue["field"] for issue in caught.exception.diagnostics["issues"]],
                         ["param.em_spat", "param.em_cnat", "param.em_cnat2"])
        with self.assertRaisesRegex(ValueError, "invalid character instance"):
            inventory._encode_character(legacy)
        for value, actual in (([], "array"), ("private-data", "string")):
            with self.subTest(actual=actual), self.assertRaises(inventory.FormationUnavailable) as caught:
                formation_equipment(value)
            self.assertEqual(caught.exception.diagnostics["issues"][0]["field"], "$")
            self.assertEqual(caught.exception.diagnostics["issues"][0]["actual"], actual)

    def test_valid_instances_and_explicit_or_padded_empty_slots_are_unchanged(self):
        character = CharacterInventoryTests.character(41, 9)
        equipment = formation_equipment(character)["equipData"]
        slots = equipment["tbl_list"][1]["charaList"]
        self.assertEqual([slot["char_id"] for slot in slots], [-1, -1, -1, -1, 41])
        self.assertEqual(slots[4], character)
        for table in equipment["tbl_list"]:
            self.assertEqual(len(table["charaList"]), 5)
            for slot in table["charaList"]:
                self.assertEqual(inventory._clone_issues(slot), [])
        self.assertEqual(equipment["tbl_list"][1]["charaList"][0]["char_id"], -1)
        self.assertEqual(equipment["tbl_list"][1]["charaList"][0]["param"]["em_name"], "")


class CharacterInventoryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = test_db(self.directory.name)
        # These fixture units are synthetic, independent of the published starter catalog.
        fixtures.publish_rarities(self.db, {key: self.character(key) for key in range(1, 13)})
        fixtures.create_saves(self.db, [("a", 1), ("b", 1)])
        inventory.initialize(self.db)
        inventory.initialize(self.db)

    @staticmethod
    def character(char_id=7, serial_no=1):
        return {"char_id": char_id, "serial_no": serial_no, "lv": 1, "exp": 0,
                "param": {"rarity_id": 0, "em_id": char_id, "em_name": "例", "model_id": 7,
                          "em_spat": {}, "em_cnat": {}, "em_cnat2": {}},
                "awake_param": {},
                "skill": [], "grace": [], "new_flag": True}

    @staticmethod
    def table(table_id, *slots):
        return {"tblId": table_id, "slotList": list(slots)}

    def test_appearance_changes_only_at_documented_awakening_level(self):
        from game import character_definitions
        catalog = character_definitions.load(self.db)
        unit = character_definitions.stock_character(catalog, 5265, db=self.db)
        self.assertEqual(inventory.display_model(unit), 5265)
        self.assertTrue(catalog[5103]["resource_only"])
        unit["awake_param"]["lv"] = 30
        inventory.grant(self.db, "a", unit)
        second = copy.deepcopy(unit)
        second["serial_no"] = 1
        second["awake_param"]["lv"] = 31
        inventory.grant(self.db, "a", second)
        units = inventory.stock(self.db, "a", catalog)["stock_array"]
        self.assertEqual([inventory.display_model(row) for row in units], [5265, 305265])
        self.assertEqual(catalog[9303]["costume_model_id"], 309304)
        self.assertEqual(catalog[9304]["costume_model_id"], 309304)
        self.assertIsNone(catalog[5265]["costume_model_id"])

    def test_inventory_preserves_instances_and_isolates_users(self):
        first, second = self.character(), self.character(serial_no=2)
        self.assertTrue(inventory.grant(self.db, "a", first))
        inventory.grant(self.db, "a", second)
        inventory.grant(self.db, "b", self.character(9))
        self.assertEqual(inventory.stock(self.db, "a"), {"stock_array": [first, second]})
        self.assertEqual(inventory.mypage_stock(self.db, "a"), {"stockCharaList": [first, second]})
        self.assertEqual(inventory.count(self.db, "a"), {"num": 2})
        self.assertEqual(inventory.count(self.db, "b"), {"num": 1})
        self.assertIsNone(inventory.stock(self.db, "missing"))
        self.assertIsNone(inventory.count(self.db, "missing"))
        self.assertIsNone(inventory.grant(self.db, "missing", first))
        with self.assertRaises(StorageConflict):
            inventory.grant(self.db, "a", first)

    def test_collection_uses_distinct_owned_character_parameters(self):
        first = self.character(7, 1)
        inventory.grant(self.db, "a", first)
        inventory.grant(self.db, "a", self.character(7, 2))
        inventory.grant(self.db, "a", self.character(9, 1))
        inventory.grant(self.db, "b", self.character(10, 1))
        catalog = {key: {"param": self.character(key)["param"], "collection_no": key}
                   for key in (7, 9)}
        result = character_collection.from_stock(inventory.stock(self.db, "a"), catalog)
        self.assertEqual([entry["collection_no"] for entry in result["chara_array"]], [7, 9])
        self.assertEqual(result["chara_array"][0]["param"], first["param"])
        self.assertTrue(all(entry["got_flag"] and entry["find_flag"]
                            for entry in result["chara_array"]))
        entries = character_collection.from_stock({"stock_array": []}, catalog)["chara_array"]
        self.assertEqual(entries, [])

    def test_collection_does_not_invent_identity_from_paired_resources(self):
        root = "/~app03/AssetBundles/v63000/Android/UI/"
        paths = [
            root + "img_character/texture_char/No_1.assetbundle",
            root + "img_character_s/texture_char_s/S_No_1.assetbundle",
            root + "img_character/texture_char/No_2.assetbundle",
            root + "img_character_s/texture_char_s/S_No_2.assetbundle",
            root + "img_character/texture_char/No_3.assetbundle",
            root + "img_character_s/texture_char_s/S_No_04.assetbundle",
        ]
        stock = {"stock_array": [{"char_id": 7, "param": {"em_id": 7, "model_id": 1}}]}
        catalog = {7: {"param": stock["stock_array"][0]["param"], "collection_no": 5}}
        result = character_collection.from_stock(stock, catalog, resource_paths=paths)["chara_array"]
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["param"]["em_id"], 7)
        self.assertTrue(result[0]["got_flag"])
        self.assertTrue(result[0]["find_flag"])
        self.assertEqual(result[0]["collection_no"], 5)

    def test_collection_requires_complete_identity_for_unlisted_stock(self):
        catalog = {9: {"param": {"em_id": 9, "em_name": "Named", "model_id": 4, "rarity_id": 3},
                       "collection_no": 8}}
        stock = {"stock_array": [{"char_id": 7, "param": {"em_id": 7, "model_id": 2}}]}
        with self.assertRaises(LookupError):
            character_collection.from_stock(stock, catalog)
        catalog[7] = {"param": stock["stock_array"][0]["param"], "collection_no": 7}
        entries = character_collection.from_stock(stock, catalog, acquired={9})["chara_array"]
        self.assertEqual([entry["param"]["em_id"] for entry in entries], [7, 9])
        self.assertEqual(entries[1]["param"]["em_name"], "Named")
        self.assertEqual(entries[1]["param"]["rarity_id"], 3)
        self.assertFalse(entries[1]["got_flag"])

    def test_costume_records_never_grant_or_replace_base_discovery(self):
        catalog = {key: {"param": {"em_id": key, "model_id": model}, "collection_no": key}
                   for key, model in ((7, 530), (8, 300530), (300000, 1), (9, 300000))}
        self.assertEqual(character_collection.from_ids({8}, {300000, 9}, catalog)["chara_array"], [])
        entries = character_collection.from_ids({8}, {7}, catalog)["chara_array"]
        self.assertEqual([(e["param"]["em_id"], e["got_flag"], e["find_flag"]) for e in entries],
                         [(7, False, True)])
        self.assertFalse(character_collection.is_public(8, catalog[8]))

    def test_serial_and_discovery_survive_consumption_without_startup_backfill(self):
        inventory.grant(self.db, "a", self.character(7, 8))
        inventory.grant(self.db, "a", self.character(7, 2))
        with database.character.character_inventory_transaction(self.db, write=True, auto_commit=True) as tx:
            tx.synthesis_delete_character("a", 7, 8)
            tx.synthesis_delete_character("a", 7, 2)
        self.assertEqual(database.character.collection_state(self.db, "a"), (set(), {7}))
        statements = []
        with connect(self.db) as conn:
            with mock.patch.object(database.character, "connect") as opened, trace_sql(conn, statements):
                opened.return_value.__enter__.return_value = conn
                inventory.initialize(self.db)
            self.assertFalse(any("MAX(SERIAL_NO)" in sql.upper() for sql in statements))
            self.assertEqual(conn.execute("SELECT last_serial FROM draw_serials WHERE user_id='a' "
                                          "AND char_id=7").fetchone(), (8,))
        self.assertEqual(database.character.collection_state(self.db, "a"), (set(), {7}))

    def test_collection_history_does_not_change_stock(self):
        stock = {"stock_array": [{"char_id": 7, "param": {"em_id": 7, "model_id": 2}}]}
        catalog = {7: {"param": stock["stock_array"][0]["param"], "collection_no": 7},
                   9: {"param": {"em_id": 9, "model_id": 4}, "collection_no": 8}}
        entries = character_collection.from_stock(stock, catalog, acquired={9})["chara_array"]
        self.assertTrue(all(entry["find_flag"] for entry in entries))
        self.assertFalse(entries[1]["got_flag"])
        normal = character_collection.from_stock(stock, catalog)["chara_array"]
        self.assertTrue(normal[0]["got_flag"])
        self.assertEqual(len(normal), 1)
        self.assertEqual(len(stock["stock_array"]), 1)

    def test_test_starter_bootstrap_is_atomic_and_does_not_replace_state(self):
        starter = self.character(1, 0)
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(
                lambda _: inventory.initialize_starter_inventory(self.db, "a", starter), range(8)))
        self.assertEqual(results, [True] * 8)
        self.assertEqual(inventory.count(self.db, "a"), {"num": 1})
        slots = inventory.equip_data(self.db, "a")["equipData"]["tbl_list"][0]["charaList"]
        self.assertEqual(slots[0], starter)
        self.assertEqual([slot["char_id"] for slot in slots[1:]], [-1] * 4)
        for slot in slots[1:]:
            self.assertEqual((slot["serial_no"], slot["lv"], slot["exp"]), (0, 0, 0))
            self.assertEqual(slot["param"]["em_name"], "")
            for name in ("em_spat", "em_cnat", "em_cnat2"):
                self.assertIsInstance(slot["param"][name], dict)
            self.assertIsInstance(slot["awake_param"], dict)
        inventory.grant(self.db, "a", self.character(7, 1))
        inventory.save_formation(self.db, "a", 0, [self.table(0, {"id": 7, "sn": 1})])
        self.assertTrue(inventory.initialize_starter_inventory(self.db, "a", starter))
        self.assertEqual(inventory.count(self.db, "a"), {"num": 2})
        self.assertEqual(inventory.equip_data(self.db, "a")["equipData"]["tbl_list"][0]["charaList"][0],
                         self.character(7, 1))
        self.assertIsNone(inventory.initialize_starter_inventory(self.db, "missing", starter))
        with self.assertRaises(ValueError):
            inventory.initialize_starter_inventory(self.db, "b", self.character(2, 0))
        inventory.grant(self.db, "b", self.character(9, 1))
        with self.assertRaises(LookupError):
            inventory.initialize_starter_inventory(self.db, "b", starter)
        self.assertEqual(inventory.count(self.db, "b"), {"num": 1})

    def test_formation_round_trip_and_partial_update(self):
        first, second = self.character(), self.character(serial_no=2)
        inventory.grant(self.db, "a", first)
        inventory.grant(self.db, "a", second)
        one, two = {"id": 7, "sn": 1}, {"id": 7, "sn": 2}
        inventory.save_formation(self.db, "a", 0, [
            self.table(0, one, None, two), self.table(1, two),
        ])
        equip = inventory.equip_data(self.db, "a")["equipData"]
        self.assertEqual(equip["equip_tbl_id"], 0)
        self.assertEqual([[slot["char_id"] for slot in table["charaList"]]
                          for table in equip["tbl_list"]], [[7, -1, 7, -1, -1], [7, -1, -1, -1, -1]])
        self.assertEqual(equip["tbl_list"][0]["charaList"][0], first)
        self.assertEqual(equip["tbl_list"][0]["charaList"][2], second)
        inventory.save_formation(self.db, "a", 0, [self.table(0, two)])
        inventory.save_formation(self.db, "a", 1, [])
        equip = inventory.equip_data(self.db, "a")["equipData"]
        self.assertEqual(equip["equip_tbl_id"], 1)
        self.assertEqual([table["charaList"][0] for table in equip["tbl_list"]], [second, second])
        self.assertTrue(all(len(table["charaList"]) == 5 for table in equip["tbl_list"]))
        self.assertIsNone(inventory.equip_data(self.db, "missing"))
        with self.assertRaises(LookupError):
            inventory.equip_data(self.db, "b")

    def test_invalid_or_unowned_data_never_changes_formation(self):
        inventory.grant(self.db, "a", self.character())
        inventory.grant(self.db, "b", self.character(8))
        one = {"id": 7, "sn": 1}
        inventory.save_formation(self.db, "a", 0, [self.table(0, one)])
        before = inventory.equip_data(self.db, "a")
        with self.assertRaises(LookupError):
            inventory.save_formation(self.db, "a", 0, [self.table(0, {"id": 8, "sn": 1})])
        with self.assertRaises(LookupError):
            inventory.save_formation(self.db, "a", 5, [self.table(0, None)])
        for selected, tables in (
            (True, [self.table(0, one)]), (0, [self.table(0, one, one)]),
            (0, [self.table(0, {"id": True, "sn": 1})]),
            (0, [self.table(0, one), self.table(0, one)]),
        ):
            with self.subTest(tables=tables), self.assertRaises(ValueError):
                inventory.save_formation(self.db, "a", selected, tables)
        self.assertEqual(inventory.equip_data(self.db, "a"), before)
        self.assertIsNone(inventory.save_formation(self.db, "missing", 0, [self.table(0, one)]))

    def test_repeated_slots_share_reads_but_never_mutations(self):
        slots = []
        for serial in range(1, 6):
            inventory.grant(self.db, "a", self.character(7, serial))
            slots.append({"id": 7, "sn": serial})
        for size, width in ((1, 1), (1, 5), (3, 5)):
            tables = [self.table(n, *slots[:width]) for n in range(size)]
            inventory.save_formation(self.db, "a", 0, tables)
            with database.character.character_inventory_transaction(self.db, snapshot=True) as tx:
                queries = []
                with trace_sql(tx.definition_connection(), queries):
                    rows = tx.formation_data("a")
                self.assertEqual(len(queries), 2)
                self.assertEqual(sum(row[4] is not None for row in rows), size * width)
                if size > 1:
                    rows[0][4]["param"]["model_id"] = 99
                    self.assertEqual(rows[5][4]["param"]["model_id"], 7)

    def test_missing_formation_character_is_not_reported_as_empty_slot(self):
        inventory.grant(self.db, "a", self.character())
        inventory.save_formation(self.db, "a", 0, [self.table(0, {"id": 7, "sn": 1}, None)])
        with connect(self.db) as connection, connection:
            connection.execute("DELETE FROM character_instances WHERE user_id = ? AND char_id = ?",
                               ("a", 7))
        with self.assertRaisesRegex(LookupError, "missing from inventory") as error:
            inventory.equip_data(self.db, "a")
        self.assertEqual(error.exception.reason, "formation_inventory_reference_missing")
        self.assertEqual((error.exception.diagnostics["table_id"],
                          error.exception.diagnostics["slot_position"],
                          error.exception.diagnostics["char_id"],
                          error.exception.diagnostics["serial_no"]), (0, 0, 7, 1))

    def test_home_party_preserves_empty_positions_without_loading_model_zero(self):
        character = self.character()
        character["param"]["em_attribute"] = 2
        inventory.grant(self.db, "a", character)
        inventory.save_formation(self.db, "a", 0, [self.table(0, None, {"id": 7, "sn": 1})])
        self.assertEqual(inventory.home_party(self.db, "a"), [
            {"iImageNo": -1, "iAttribute": 0}, {"iImageNo": 7, "iAttribute": 2},
            *[{"iImageNo": -1, "iAttribute": 0} for _ in range(3)],
        ])

    def test_grant_rejects_bad_data(self):
        for character in (
            {"char_id": 7}, dict(self.character(), char_id=True),
            dict(self.character(), param={"em_id": 8}),
            dict(self.character(), exp=-1), dict(self.character(), extra=float("nan")),
        ):
            with self.subTest(character=character), self.assertRaises(ValueError):
                inventory.grant(self.db, "a", character)
        self.assertEqual(inventory.count(self.db, "a"), {"num": 0})

    def test_failed_write_rolls_back_all_tables(self):
        inventory.grant(self.db, "a", self.character())
        one = {"id": 7, "sn": 1}
        inventory.save_formation(self.db, "a", 0, [self.table(0, one), self.table(1, one)])
        before = inventory.equip_data(self.db, "a")
        replace = database.character.CharacterInventoryTransaction.replace_formation

        def fail_second(transaction, user_id, table_id, slots):
            if table_id == 1:
                raise StorageConflict("rejected")
            return replace(transaction, user_id, table_id, slots)

        with mock.patch.object(database.character.CharacterInventoryTransaction, "replace_formation", fail_second):
            with self.assertRaises(StorageConflict):
                inventory.save_formation(self.db, "a", 0, [self.table(0, None), self.table(1, None)])
        self.assertEqual(inventory.equip_data(self.db, "a"), before)

    def test_concurrent_duplicate_grant_has_one_winner(self):
        def attempt(_):
            try:
                return inventory.grant(self.db, "a", self.character())
            except StorageConflict:
                return False

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(attempt, range(2)))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(inventory.count(self.db, "a"), {"num": 1})


if __name__ == "__main__":
    unittest.main()
