from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

import character_definitions
import character_evolution
from database import definitions
import moffani
from tools import restore_fc2, restore_moffani


class MoffaniTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "definitions.sqlite"
        shutil.copyfile(definitions.DEFAULT_PATH, self.path)

    def test_full_catalog_and_independent_book_numbers(self):
        rows = moffani.records()
        self.assertEqual(len(rows), 5198)
        self.assertEqual(sum(map(moffani.reviewed, rows.values())), 5179)
        self.assertEqual(rows[7340]["BookNumber"], "17255")
        self.assertFalse(moffani.reviewed(rows[9963]))
        self.assertTrue(all(no is None for _, no, *_ in moffani.evidence()))
        before = self.path.read_bytes()
        preview = restore_moffani.restore(self.path)
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(preview, restore_moffani.restore(self.path, commit=True))
        self.assertEqual(restore_moffani.restore(self.path), [])
        catalog = character_definitions.load(self.path)
        for item in catalog.values():
            row = rows.get(item["model_id"])
            if row and moffani.reviewed(row):
                expected = "幻聖果心居士" if item["model_id"] == 116 else row["Japanese"]
                self.assertEqual(item["name"], expected)
                self.assertEqual(item["star_level"], int(row["Rarity"]))
                self.assertEqual(item["param"]["em_attribute"], int(row["Attribute"]) - 1)
        self.assertEqual(catalog[7340]["collection_no"], 4697)
        self.assertEqual(catalog[482]["name"], "武蔵")
        self.assertEqual(catalog[21]["star_id"], 0)
        self.assertFalse((self.path.parent / "users.sqlite").exists())

    def test_fc2_routes_and_editor_names(self):
        restore_fc2.restore(self.path, commit=True)
        original = character_definitions.load(self.path)
        restore_moffani.restore(self.path, commit=True)
        current = character_definitions.load(self.path)
        self.assertEqual(character_evolution.routes(current), character_evolution.routes(original))
        self.assertEqual(current[2]["name"], "修業中の慶次郎")
        for key, item in original.items():
            for field in ("collection_no", "model_id"):
                self.assertEqual(current[key][field], item[field])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE characters SET name='指定名' WHERE id=482")
            db.execute("UPDATE character_parameters SET em_name='指定名' WHERE id=482")
        self.assertEqual(restore_moffani.restore(self.path, commit=True), [])
        self.assertEqual(character_definitions.load(self.path)[482]["name"], "指定名")

    def test_reject_inconsistent_model_and_seed(self):
        with self.assertRaises(ValueError):
            restore_moffani.restore(definitions.DEFAULT_PATH, commit=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE character_parameters SET model_id=2 WHERE id=1")
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "inconsistent model"):
            restore_moffani.restore(self.path, commit=True)
        self.assertEqual(self.path.read_bytes(), before)
