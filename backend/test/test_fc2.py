from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

import character_collection
import character_definitions
import character_evolution
import character_inventory
import character_synthesis
import database.character
from database import definitions, wallet
import game_views
import play_actions
import puzzle_rules
import restore_characters
from tools import audit_characters, restore_fc2
from . import fixtures


class Fc2Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = self.root / "definitions.sqlite"
        shutil.copyfile(definitions.DEFAULT_PATH, self.db)

    def test_evidence_requires_printed_number_and_unique_reviewed_model(self):
        rows = json.loads(restore_fc2.FC2.read_text(encoding="utf-8"))
        reviewed = restore_fc2.reviewed(rows)
        self.assertEqual(len(rows), 1064)
        self.assertEqual(len({r["number"] for r in rows}), 1025)
        self.assertEqual(len(reviewed), 528)
        self.assertTrue(all(r["pages"] and not any(".png" in s or ".jpg" in s for s in r["pages"])
                            for r in rows))
        self.assertEqual(reviewed[141]["number"], 121)
        self.assertEqual(reviewed[164]["number"], 144)
        self.assertEqual(reviewed[164]["materials"].count("魔の神酒"), 2)
        self.assertNotIn("maxLevel", reviewed[142])
        self.assertTrue(all("model" not in r for r in rows if r["number"] in (921, 1097, 1395)))
        self.assertEqual(restore_fc2.reviewed([{"number": 12, "image": "face121.png"}]), {})
        with self.assertRaises(ValueError):
            restore_fc2.reviewed([reviewed[141], dict(reviewed[141], model=123)])
        with self.assertRaises(ValueError):
            restore_fc2.reviewed([reviewed[141], dict(reviewed[141], number=123)])
        with self.assertRaises(ValueError):
            restore_fc2.restore(definitions.DEFAULT_PATH, commit=True)

    def test_preview_apply_and_replay_without_a_user_database(self):
        before = self.db.read_bytes()
        preview = restore_fc2.restore(self.db)
        self.assertEqual(before, self.db.read_bytes())
        self.assertIn(164, preview)
        self.assertEqual(preview, restore_fc2.restore(self.db, commit=True))
        self.assertEqual(restore_fc2.restore(self.db), [])
        self.assertFalse((self.root / "users.sqlite").exists())
        catalog = character_definitions.load(self.db)
        self.assertEqual(len({row["collection_no"] for row in catalog.values()}), len(catalog))
        self.assertTrue(all(r["param"]["book_no"] == r["collection_no"] for r in catalog.values()))
        self.assertEqual((catalog[22]["star_level"], catalog[22]["name"]), (2, "熱血隊長"))
        self.assertEqual((catalog[21]["star_id"], catalog[21]["star_level"]), (0, 1))
        self.assertEqual(catalog[1]["param"]["em_hpmax"], 281)
        self.assertEqual([catalog[k]["star_level"] for k in range(788, 792)], [4, 5, 6, 7])
        p = catalog[164]["param"]
        self.assertEqual([p[k] for k in ("em_id", "model_id", "book_no", "em_hpmini", "em_hpnow",
                                        "em_hpmax", "cost")], [164, 164, 144, 1925, 1925, 3638, 24])
        self.assertEqual(p["em_spat"]["em_spatname"], "神荒れ")
        self.assertEqual([p[k] for k in puzzle_rules.AWAKE_THRESHOLDS], [12, 0, 0])
        self.assertEqual(catalog[163]["param"]["em_cnat"]["em_cnat_leaderat"], 0.2)
        self.assertEqual(catalog[180]["param"]["em_cnat"]["em_cnat_friendat"], 0.4)
        self.assertEqual(catalog[145]["param"]["em_cnat"]["em_cnat_countup"], 3)
        p = catalog[4]["param"]
        self.assertEqual(len(puzzle_rules.active_skills(p, 19)), 1)
        for level, value in ((20, 1.5), (50, 1.75), (99, 2.0)):
            skill = puzzle_rules.active_skills(p, level)[1]
            self.assertEqual((skill["em_cnattypeid"], skill["em_cnat_green"], skill["em_cnat_red"]),
                             (39, value, 1.0))
        self.assertFalse(any(r["defects"] for r in audit_characters.catalog(self.db)))

    def test_fc2_after_initial_sources_resolves_collaboration_and_awakening_together(self):
        paths = fixtures.two_databases(self.root)
        restore_characters.restore(paths, commit=True)
        restore_fc2.restore(self.db, commit=True)
        catalog = character_definitions.load(paths)
        self.assertEqual([catalog[k]["collection_no"] for k in (5004, 5005, 5006, 791)], [732, 733, 734, 742])
        self.assertEqual(restore_fc2.restore(self.db), [])

    def test_conflict_and_invalid_awakening_roll_back_the_entire_import(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE characters SET name='Edited' WHERE collection_no=740")
            db.execute("UPDATE character_parameters SET em_name='Edited' WHERE book_no=740")
        before = self.db.read_bytes()
        with self.assertRaisesRegex(ValueError, "collection No.740"):
            restore_fc2.restore(self.db, commit=True)
        self.assertEqual(before, self.db.read_bytes())
        with self.assertRaises(ValueError):
            list(restore_fc2.slots(dict(number=2, skills=["A", "B [+25]", "C [+20]"])))

    def test_new_game_awakening_uses_real_character_keys_and_preserves_discovery(self):
        paths = fixtures.two_databases(self.root)
        with closing(sqlite3.connect(self.db)) as db, db:
            for table in ("characters", "character_parameters"):
                db.execute(f"UPDATE {table} SET model_id=1579-model_id WHERE id IN (789,790)")
        restore_fc2.restore(self.db, commit=True)
        self.assertEqual(character_synthesis.load_rules(self.db)["awakening_materials"],
                         [dict(chara_id=i, rarity=limit) for i, limit in ((788, 4), (790, 5), (789, 6), (791, 7))])
        fixtures.create_saves(paths, [("new", 1)])
        character_inventory.initialize(paths)
        wallet.initialize_wallets(paths)
        fixtures.insert_wallet(paths, "new", 100000, 0)
        catalog = character_definitions.load(paths)
        for key in (3, 788, 790):
            character_inventory.grant(paths, "new", character_definitions.stock_character(catalog, key))
        with self.assertRaisesRegex(ValueError, "invalid awakening material"):
            character_synthesis.synthesize(paths, "new", (3, 0), [(788, 0)], "awake", catalog=catalog)
        result = character_synthesis.synthesize(paths, "new", (3, 0), [(790, 0)], "awake", catalog=catalog)
        self.assertEqual(result["new_param"]["awake_param"]["lv"], 1)
        state = database.character.collection_state(paths, "new")
        entries = character_collection.from_ids(*state, catalog)["chara_array"]
        self.assertEqual([(r["collection_no"], r["got_flag"], r["find_flag"]) for r in entries],
                         [(3, True, True), (739, True, True), (740, False, True)])
        self.assertEqual(database.character.collection_state(paths, "new"), state)

    def test_evolution_uses_reciprocal_forms_and_actual_source_awakening(self):
        paths = fixtures.two_databases(self.root)
        restore_fc2.restore(self.db, commit=True)
        fixtures.create_saves(paths, [("new", 1)])
        character_inventory.initialize(paths)
        wallet.initialize_wallets(paths)
        fixtures.insert_wallet(paths, "new", 100000, 0)
        catalog = character_definitions.load(paths)
        routes = character_evolution.routes(catalog)
        self.assertEqual(len(routes), 157)
        self.assertEqual([routes[k] for k in (1, 2, 3)], [2, 3, 4])
        self.assertNotIn(4, routes)
        self.assertNotIn(3, character_evolution.routes({**catalog, 4: dict(catalog[4], model_id=42)}))
        rules = character_synthesis.load_rules(self.db)
        for stars, level, expected in ((3, 11, 3), (4, 1, 0), (5, 0, 0), (5, 1, 1),
                                       (5, 81, 40), (6, 1, 1), (6, 40, 30), (6, 99, 74)):
            result = character_evolution.awakening(dict(star_level=stars), catalog[4], level, rules)
            self.assertEqual(result["lv"], expected)
        for sn, level in ((0, 1), (1, 40)):
            unit = character_definitions.stock_character(catalog, 3, sn)
            unit["awake_param"]["lv"] = level
            character_inventory.grant(paths, "new", unit)
        self.assertEqual(game_views.handle(paths, "new", "evo_chara", {}, catalog, True),
                         {"em_id_array": [{"em_id": 3}]})
        preview = play_actions.handle(paths, "new", "evo_chara_id", dict(em_id=3, awake_lv=40), catalog)
        self.assertEqual((preview["evo_chara_id"], preview["awake_param"]["lv"]), (4, 20))
        self.assertEqual(catalog[4]["awake_param"]["lv"], 0)
        data = dict(src_id=3, src_sn=1, dst_id=4, awake_lv=99,
                    material_array=[dict(item_type=1, item_id=3, item_sn=0)])
        with self.assertRaises(ValueError):
            play_actions.handle(paths, "new", "evo_compo", dict(data, dst_id=8), catalog)
        with self.assertRaises(LookupError):
            play_actions.handle(paths, "new", "evo_compo",
                                dict(data, material_array=[dict(item_type=1, item_id=3, item_sn=9)]), catalog)
        play_actions.handle(paths, "new", "evo_compo", data, catalog)
        with database.character.character_inventory_transaction(paths) as tx:
            self.assertIsNone(tx.synthesis_character("new", 3, 1))
            evolved = tx.synthesis_character("new", 4, 0)
            self.assertEqual(evolved["awake_param"], preview["awake_param"])
            self.assertEqual(len(evolved["skill"]), 2)
            self.assertEqual(tx.wallet_balance("new")[0], 99900)
        entries = character_collection.from_ids(*database.character.collection_state(paths, "new"), catalog)
        self.assertEqual([(r["collection_no"], r["got_flag"], r["find_flag"]) for r in entries["chara_array"]],
                         [(3, False, True), (4, True, True)])
