import sqlite3
import tempfile
import unittest

import character_definitions
import character_inventory
import database.player
from database import core
from tools import restore_posters as posters
from . import fixtures


class PosterTests(unittest.TestCase):
    def test_skill_sources_and_independent_levels(self):
        rows = posters.read("character_panels.json")
        texts = posters.read("character_poster_skills.json")
        urls = posters.read("character_poster_urls.json")
        pages = posters.read("character_poster_pages.json")
        self.assertEqual({int(k) for k in urls}, {p for indices in pages.values() for p in indices})
        labels = {s.split(" [+")[0].replace(" LV", "LV") for row in rows.values()
                  for s in [*row.get("skills", []), row.get("otherAbility")] if s}
        self.assertEqual(set(texts), labels)
        for name, text in texts.items():
            self.assertTrue(text["description"].strip(), name)
            if text.get("inferred"):
                self.assertFalse(texts[text["basedOn"]].get("inferred"))
            elif "detailModel" in text:
                self.assertIn("detailImage", rows[str(text["detailModel"])])
            else:
                self.assertIn(str(text["poster"]), urls)
        self.assertEqual(len({r["number"] for r in rows.values() if "number" in r}), 18)

    def test_fill_only_unique_empty_descriptions(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE skills(id INTEGER PRIMARY KEY, name TEXT, description TEXT)")
        db.executemany("INSERT INTO skills(name,description) VALUES (?,?)", [
            ("山に籠る者LV1", ""), ("山に籠る者LV2", ""), ("山に籠る者LV3", "custom"),
            ("山に籠る者LV9", ""), ("鷹の爪団総統", ""), ("聖の召喚LV3", ""), ("聖の召喚LV3", "")])
        posters.fill_poster_descriptions(db)
        results = [r[0] for r in db.execute("SELECT description FROM skills ORDER BY id")]
        self.assertIn("8連激", results[0])
        self.assertTrue(results[1].startswith("（推定）"))
        self.assertEqual(results[2:4], ["custom", ""])
        self.assertTrue(results[4])
        self.assertEqual(results[5:], ["", ""])
        before = db.total_changes
        posters.fill_poster_descriptions(db)
        self.assertEqual(db.total_changes, before)

    def test_panels_and_guides(self):
        models = posters.read("character_posters.json")
        posters_by_id = posters.read("character_poster_urls.json")
        guides = posters.read("character_guides.json")
        self.assertEqual(len(guides), 155)
        self.assertTrue(guides["4626"]["conflict"])
        self.assertEqual(guides["6525"]["sources"], [222, 224])
        for item in models.values():
            if "poster" in item:
                self.assertTrue(posters_by_id[str(item["poster"])].startswith("https://www.racjin.co.jp/pazani/"))
            if "guideNo" in item:
                guide = guides[str(item["guideNo"])]
                self.assertEqual((item["name"], item["stars"]), (guide["name"], guide["stars"]))
            if item.get("estimatedCost"):
                self.assertEqual(item["cost"], {5: 18, 6: 23}[item["stars"]])

    def test_transaction_restores_edits_and_numbered_panels(self):
        import restore_characters

        with tempfile.TemporaryDirectory() as folder:
            paths = fixtures.two_databases(folder)
            database.player.initialize_saves(paths)
            character_inventory.initialize(paths)
            restore_characters.restore(paths, commit=True)
            restore_characters.restore(paths, artwork=True, commit=True)
            with core.connect(paths) as db:
                db.execute("UPDATE character_parameters SET cost=45 WHERE id=5394")
                db.commit()
            preview = posters.restore(paths)
            self.assertIn(5394, preview)
            self.assertEqual(character_definitions.load(paths)[5396]["star_id"], 0)
            self.assertEqual(posters.restore(paths, True), preview)
            self.assertEqual(posters.restore(paths), [])
            catalog = character_definitions.load(paths)
            by_number = {v["collection_no"]: v for v in catalog.values()}
            self.assertEqual(by_number[4312]["model_id"], 4965)
            self.assertEqual(by_number[4312]["star_id"], 6)
            self.assertEqual(by_number[4589]["param"]["awake_skill_3"], 50)
            self.assertEqual(by_number[5196]["param"]["cost"], 23)
            self.assertEqual(catalog[5396]["param"]["em_hpmax"], 3406)
            self.assertEqual(catalog[5396]["param"]["cost"], 28)
            self.assertEqual(catalog[5394]["param"]["cost"], 18)
            self.assertEqual(next(v["name"] for v in catalog.values() if v["model_id"] == 5315),
                             "ハンゾウ“過去”")
