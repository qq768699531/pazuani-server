import tempfile
import unittest

from tests.mysql_instance import test_db
from tools.character_data.character_sources import research_data
from game import character_definitions
from game import character_inventory
import database.player
from database import core
from tools import skill_research
from tools import restore_posters as posters


class PosterTests(unittest.TestCase):
    def test_skill_sources_and_independent_levels(self):
        rows = research_data.panels
        texts = research_data.poster_skills
        urls = research_data.poster_urls
        pages = research_data.poster_pages
        self.assertEqual({int(k) for k in urls}, {p for indices in pages.values() for p in indices})
        labels = {s.split(" [+")[0].replace(" LV", "LV") for row in rows.values()
                  for s in [*row.get("skills", []), row.get("otherAbility"), row.get("abilityTitle"), row.get("alternateSkill")] if s}
        self.assertEqual(set(texts), labels)
        for name, text in texts.items():
            self.assertTrue(text["description"].strip(), name)
            index, description = skill_research.lookup(name)
            self.assertIsNotNone(index, name)
            self.assertIn(text["description"], description)
            if "wikiName" in text:
                self.assertEqual(skill_research.lookup(text["wikiName"]), (index, description))
            if text.get("inferred"):
                self.assertFalse(texts[text["basedOn"]].get("inferred"))
                self.assertEqual(index, skill_research.lookup(text["basedOn"])[0], name)
                self.assertTrue(description.startswith("（推定）"))
            elif "image" in text:
                self.assertTrue(text["image"].startswith("https://"))
            elif "detailModel" in text:
                self.assertIn("detailImage", rows[str(text["detailModel"])])
            else:
                self.assertIn(str(text["poster"]), urls)
        self.assertEqual(len({r["number"] for r in rows.values() if "number" in r}), 19)
        self.assertEqual(rows["5023"]["number"], 824)
        self.assertEqual(research_data.screens["828"]["currentNumber"], 824)

    def test_skill_families_keep_qualifiers_and_a_direct_source(self):
        for family, row in skill_research.FAMILIES.items():
            if "basedOn" in row:
                base = skill_research.FAMILIES[row["basedOn"]]
                self.assertNotIn("basedOn", base)
                self.assertFalse(base.get("unverified"))
                self.assertEqual(row["type"], base["type"], family)
            elif "posterSkill" in row:
                self.assertFalse(skill_research.POSTERS[row["posterSkill"]].get("inferred"))
            else:
                self.assertTrue(set(row) & {"images", "screens", "fc2", "guide", "famitsu", "post", "announcement"}, family)
        for name, index in (("火の刀LV3", 0), ("火の刀・陣LV1", 64), ("背水の陣LV2", 22),
                            ("背水の陣・改LV2", 51), ("氷消しの達人LV1", 41), ("氷消しの達人・極LV1", 82),
                            ("急所突き・炎LV2", 28), ("神気回天・嵐LV4", 75), ("我武者羅の陣", 76),
                            ("多色攻擊・炎氷嵐魔LV2", 58), ("登用の達人LV5", 7), ("大将の采配", 102)):
            self.assertEqual(skill_research.lookup(name)[0], index, name)
        self.assertEqual(skill_research.lookup("火の刀・不明LV1"), (None, ""))
        self.assertEqual(skill_research.lookup("幻惑戦法LV4"), (68, ""))
        self.assertTrue(skill_research.lookup("小夜時雨の太刀LV2")[1].startswith("（推定）"))

    def test_fill_only_unique_empty_descriptions(self):
        import tempfile
        from database.core import connect
        from tests.mysql_instance import test_db
        db = self.enterContext(connect(test_db(self.enterContext(tempfile.TemporaryDirectory()))))
        db.execute("DELETE FROM skills")
        db.executemany("INSERT INTO skills(id,name,description,effect_id) VALUES (?,?,?,?)",
                       [(i,n,d,i) for i,(n,d) in enumerate([
            ("山に籠る者LV1", ""), ("山に籠る者LV2", ""), ("山に籠る者LV3", "custom"),
            ("山に籠る者LV9", ""), ("鷹の爪団総統", ""), ("聖の召喚LV3", ""), ("聖の召喚LV3", "")])])
        posters.fill_poster_descriptions(db)
        results = [r[0] for r in db.execute("SELECT description FROM skills ORDER BY id")]
        self.assertIn("8連激", results[0])
        self.assertTrue(results[1].startswith("（推定）"))
        self.assertEqual(results[2:4], ["custom", ""])
        self.assertTrue(results[4])
        self.assertEqual(results[5:], ["", ""])
        posters.fill_poster_descriptions(db)
        self.assertEqual(results, [r[0] for r in db.execute("SELECT description FROM skills ORDER BY id")])

    def test_panels_and_guides(self):
        models = research_data.posters
        posters_by_id = research_data.poster_urls
        guides = research_data.guides
        self.assertEqual(len(guides), 189)
        blessings = {n: row for n, row in guides.items() if 223 in row["sources"]}
        self.assertEqual(len(blessings), 36)
        self.assertEqual({n for n, row in blessings.items() if 224 in row["sources"]}, {"5072", "6673"})
        self.assertEqual(blessings["6673"]["skills"][2:], ["神気攻化・全 LV3 [+30]", "神気攻化・全 LV4 [+99]"])
        self.assertEqual(blessings["5968"]["skills"][1], "加護集めの達人 LV1 [+0]")
        self.assertEqual(blessings["5970"]["skills"][1:], [
            "加護集めの達人 LV3 [+50]", "加護集めの達人 LV4 [+15]", "加護集めの達人 LV5 [+40]"])
        self.assertTrue(blessings["6847"]["conflict"])
        self.assertEqual(guides["6487"]["skills"][2:], ["", ""])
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

    def _assert_skill_mapping(self, db):
        # GameDirector.getAbilityParam (0x78BB44) ignores 10000 independently
        # of the 127 active wire types.
        empty = db.execute("""SELECT s.id,s.name,s.description,e.* FROM skills s JOIN skill_effects e
                              ON e.id=s.effect_id WHERE e.em_cnattypeid=10000""").fetchall()
        self.assertEqual([tuple(row) for row in empty], [(2022, "なし", "なし", 2022, 10000, *([0] * 16))])
        for label, wire in db.execute("""SELECT name,em_cnattypeid FROM skills JOIN skill_effects e
                                        ON e.id=effect_id WHERE name<>'' AND e.id<>2022"""):
            self.assertIn(wire, range(1, 128), label)
            index, _ = skill_research.lookup(label)
            if index is not None:
                self.assertEqual(index + 1, wire, label)

    def test_transaction_restores_edits_and_numbered_panels(self):
        from tools import restore_characters

        with tempfile.TemporaryDirectory() as folder:
            paths = test_db(folder)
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
            with core.connect(paths) as db:
                self._assert_skill_mapping(db)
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
