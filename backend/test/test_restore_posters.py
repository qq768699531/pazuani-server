import tempfile
import unittest

import character_definitions
import character_inventory
import database.player
from database import core
from tools import restore_posters as posters
from . import fixtures


class PosterTests(unittest.TestCase):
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

    def test_transaction_preserves_edits_and_numbered_panels(self):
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
            self.assertNotIn(5394, preview)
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
            self.assertEqual(catalog[5394]["param"]["cost"], 45)
            self.assertEqual(next(v["name"] for v in catalog.values() if v["model_id"] == 5315),
                             "ハンゾウ“過去”")
