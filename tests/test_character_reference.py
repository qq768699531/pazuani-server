import tempfile
import unittest

from tests import definition_fixtures
from database.core import connect
from tests.mysql_instance import test_db
from game import character_collection, character_definitions
from tools import restore_characters
from game import character_evolution
from tools.character_data.character_sources import research_data
from tools.character_data import character_reference
from tools import complete_characters, restore_fc2, restore_character_reference, restore_posters


class CharacterReferenceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = test_db(folder.name)

    def test_summer_guide_numbers_and_scene_screens_survive_catalog_import(self):
        restore_characters.restore(self.path, commit=True)
        restore_characters.restore(self.path, artwork=True, commit=True)
        restore_posters.restore(self.path, commit=True)
        complete_characters.restore(self.path, commit=True)
        restore_fc2.restore(self.path, commit=True)
        restore_character_reference.restore(self.path, commit=True)
        # Original detail screens (204) and explicitly numbered guide rows (221–224).
        expected = {4013: 4707, 4014: 4708, 4015: 4709, 4016: 4710,
                    5485: 8271, 5507: 8204, 5508: 8205, 5509: 8206,
                    5518: 8277, 5519: 8278, 5520: 8279, 5521: 8280, 5522: 8301, 5526: 8305,
                    5553: 8179, 5554: 8180, 5563: 8529, 5564: 8530, 5565: 8531,
                    5577: 8343, 5757: 8276}
        catalog = character_definitions.load(self.path)
        acquired = {key for key, item in catalog.items() if item["model_id"] in expected.values()}
        cards = character_collection.from_ids(set(), acquired, catalog)
        self.assertEqual([(card["collection_no"], card["param"]["model_id"], card["param"]["book_no"])
                          for card in cards], [(no, model, no) for no, model in expected.items()])

    def test_full_catalog_and_independent_book_numbers(self):
        rows = character_reference.records()
        self.assertEqual(len(rows), 5198)
        self.assertEqual(sum(map(character_reference.reviewed, rows.values())), 5179)
        self.assertEqual(rows[7340]["BookNumber"], "17255")
        self.assertFalse(character_reference.reviewed(rows[9963]))
        self.assertTrue(all(no is None for _, no, *_ in character_reference.evidence()))
        before = definition_fixtures.read(self.path)
        preview = restore_character_reference.restore(self.path)
        self.assertEqual(before, definition_fixtures.read(self.path))
        self.assertEqual(preview, restore_character_reference.restore(self.path, commit=True))
        self.assertEqual(restore_character_reference.restore(self.path), [])
        catalog = character_definitions.load(self.path)
        for item in catalog.values():
            row = rows.get(item["model_id"])
            if row and character_reference.reviewed(row):
                expected = character_reference.SELECTED.get(item["model_id"], row["Japanese"])
                self.assertEqual(item["name"], expected)
                self.assertEqual(item["star_level"], int(row["Rarity"]))
                self.assertEqual(item["param"]["em_attribute"], int(row["Attribute"]) - 1)
        self.assertEqual(catalog[7340]["collection_no"], 4697)
        self.assertEqual(catalog[482]["name"], "武蔵")
        self.assertEqual(catalog[21]["star_id"], 0)

    def test_fc2_routes_and_editor_names(self):
        restore_fc2.restore(self.path, commit=True)
        original = character_definitions.load(self.path)
        restore_character_reference.restore(self.path, commit=True)
        current = character_definitions.load(self.path)
        self.assertEqual(character_evolution.routes(self.path, current),
                         character_evolution.routes(self.path, original))
        self.assertEqual(current[2]["name"], "修業中の慶次郎")
        for key, item in original.items():
            for field in ("collection_no", "model_id"):
                self.assertEqual(current[key][field], item[field])
        with connect(self.path) as db, db:
            db.execute("UPDATE characters SET name='指定名' WHERE id=482")
        self.assertEqual(restore_character_reference.restore(self.path, commit=True), [598])
        edited = character_definitions.load(self.path)
        self.assertEqual(edited[482]["name"], "指定名")
        self.assertEqual(edited[598]["name"], "指定名＋")
        with connect(self.path) as db, db:
            db.execute("UPDATE characters SET name='別名＋' WHERE id=471")
        self.assertEqual(restore_character_reference.restore(self.path, commit=True), [466])
        self.assertEqual(character_definitions.load(self.path)[466]["name"], "別名")
        self.assertEqual(restore_character_reference.restore(self.path), [])

    def test_shiny_pairs_after_fc2(self):
        restore_fc2.restore(self.path, commit=True)
        restore_character_reference.restore(self.path, commit=True)
        catalog = character_definitions.load(self.path)
        models = {item["model_id"]: item for item in catalog.values()}
        books = {item["collection_no"]: item for item in catalog.values()}
        self.assertEqual(books[575]["name"], "試衛館・土方歳三＋")
        self.assertEqual(books[576]["name"], "新選組・土方歳三＋")
        self.assertEqual(books[460]["name"], "新選組・土方歳三")
        self.assertEqual(books[312]["name"], "幻聖果心居士＋")
        self.assertEqual(models[471]["name"], "吉岡直賢＋")
        self.assertEqual(models[2837]["name"], "真田喜兵衛＋")
        for no, model in ((989, 1104), (1279, 1315), (1345, 1323), (1348, 1327)):
            self.assertEqual(books[no]["model_id"], model)
            self.assertEqual(books[no]["star_level"], 6)
        self.assertGreaterEqual(len(character_reference.shiny_pairs()), 1652)
        for base, shiny in ((517, 585), (1439, 1454), (2997, 3006), (7911, 7916),
                            (7910, 7917), (7232, 7238), (7542, 7548), (200009, 200014)):
            self.assertEqual(character_reference.shiny_pairs()[shiny][0], base)
        self.assertEqual(models[200010]["name"], "赤鬼＋")
        self.assertEqual(models[100132]["name"], "徳川家康・極")
        self.assertEqual(models[5039]["name"], "さのまる")
        self.assertEqual(models[100035]["param"]["em_attribute"], 0)
        self.assertEqual(models[100039]["param"]["em_attribute"], 4)
        self.assertEqual(models[1743]["name"], "海賊大将・村上武吉")
        self.assertNotIn(1743, character_reference.shiny_pairs())
        for model, ref in character_reference.SAME_FORMS.items():
            self.assertEqual(models[model]["name"], models[ref]["name"])
            self.assertNotIn(model, character_reference.shiny_pairs())
        for shiny, (base, _) in character_reference.shiny_pairs().items():
            a, b = models[base], models[shiny]
            self.assertEqual(b["name"], a["name"] + "＋", shiny)
            self.assertEqual(b["star_level"], a["star_level"], shiny)
            self.assertEqual(b["param"]["em_attribute"], a["param"]["em_attribute"], shiny)
            self.assertNotEqual(b["collection_no"], a["collection_no"])
        self.assertEqual(restore_character_reference.restore(self.path), [])

    def test_previous_ordinary_mislabels_and_duplicate_shiny_choice(self):
        with connect(self.path) as db, db:
            for model, name in ((7232, "新・犬川荘助＋"), (8378, "指定金時＋")):
                db.execute("UPDATE characters JOIN character_models USING(id) SET name=%s WHERE model_id=%s", (name, model))
        restore_character_reference.restore(self.path, commit=True)
        models = {item["model_id"]: item for item in character_definitions.load(self.path).values()}
        self.assertEqual(models[7232]["name"], "新・犬川荘助")
        self.assertEqual(models[7238]["name"], "新・犬川荘助＋")
        self.assertEqual(models[7865]["name"], "指定金時")
        for shiny in (7874, 8378, 8498):
            self.assertEqual(models[shiny]["name"], "指定金時＋")
        self.assertEqual(restore_character_reference.restore(self.path), [])

    def test_supplementary_portraits_preserve_ids_stats_and_editor_names(self):
        rows = character_reference.extra_portraits()
        self.assertEqual(len(rows), 147)
        self.assertEqual(rows[2133]["referenceModel"], 3830)
        self.assertEqual(len(rows[4958]["nameOptions"]), 4)
        self.assertTrue(rows[4671]["provisional"])
        with connect(self.path) as db, db:
            db.execute("UPDATE characters JOIN character_models USING(id) SET name='指定名' WHERE model_id=9030")
            db.execute("UPDATE character_parameters JOIN character_models USING(id) SET em_attribute=3 WHERE model_id=3976")
            portraits = list(db.execute("SELECT id,model_id,awake_model_id,costume_model_id "
                                        "FROM character_models ORDER BY id"))
            costs = dict(db.execute("SELECT id,cost FROM character_parameters"))
        original = character_definitions.load(self.path)
        restore_character_reference.restore(self.path, commit=True)
        current = character_definitions.load(self.path)
        seen = set()
        for key, item in original.items():
            model = item["model_id"]
            if model not in rows:
                continue
            seen.add(model)
            new = current[key]
            self.assertEqual(new["name"], "指定名" if model == 9030 else rows[model]["name"])
            self.assertEqual(new["collection_no"], item["collection_no"])
            self.assertEqual(new["model_id"], model)
            for field in ("em_hpmax", "em_atmax", "em_remax"):
                self.assertEqual(new["param"][field], item["param"][field])
            self.assertEqual(new["star_level"], rows[model]["stars"])
            expected = 3 if model == 3976 else "炎氷嵐聖魔".index(rows[model]["attribute"])
            self.assertEqual(new["param"]["em_attribute"], expected)
        with connect(self.path) as db:
            self.assertEqual(list(db.execute("SELECT id,model_id,awake_model_id,costume_model_id "
                                             "FROM character_models ORDER BY id")), portraits)
            for key, model, cost in db.execute("SELECT id,model_id,cost FROM character_parameters "
                                               "JOIN character_models USING(id)"):
                row = research_data.supplement["images"].get(str(model), research_data.panels.get(str(model), {}))
                matched = row.get("stars", 0) in (0, current[key]["star_id"])
                expected = row.get("cost", costs[key]) if matched and not row.get("estimatedCost") else costs[key]
                self.assertEqual(cost, expected, model)
        self.assertEqual(seen, rows.keys())
        self.assertEqual(current[3976]["param"]["em_attribute"], 3)
        self.assertEqual(current[5289]["star_level"], 4)
        self.assertEqual(restore_character_reference.restore(self.path), [])

    def test_images_fill_each_slot_and_preserve_other_reports(self):
        with connect(self.path) as db:
            cap = db.execute("SELECT em_maxlv FROM character_parameters JOIN character_models USING(id) "
                             "WHERE model_id=9811").fetchone()[0]
        restore_fc2.restore(self.path, commit=True)
        with connect(self.path) as db, db:
            db.execute("UPDATE characters JOIN character_models USING(id) SET name='ホロケウカムイ',star_id=5 WHERE model_id=5174")
        restore_character_reference.restore(self.path, commit=True)
        models = {item["model_id"]: item["param"] for item in character_definitions.load(self.path).values()}
        def labels(model):
            return [models[model][field]["em_cnatname"] for field in character_definitions.SKILLS]

        self.assertEqual(labels(498), ["", "斥候の達人LV1", "", ""])
        self.assertEqual(labels(2012)[0], "円陣の理力・炎LV1")
        self.assertEqual(labels(5031)[0], "笑顔と癒し")
        self.assertEqual(labels(5052)[0], "くまくま白くま")
        self.assertEqual(labels(2014), ["円陣の理力・炎LV3", "炎の円陣LV3", "反撃の達人LV2", "反撃の達人LV3"])
        self.assertEqual(labels(569)[2], "魔＋の出会いLV3")
        self.assertEqual(labels(7923)[1:], [f"連激の達人・八周年LV{i}" for i in (2, 3, 4)])
        self.assertEqual([models[7923][f"awake_skill_{i}"] for i in (1, 2, 3)], [5, 15, 35])
        self.assertEqual([models[i]["cost"] for i in (1051, 1996, 9811)], [19, 21, 25])
        self.assertEqual(models[9811]["em_maxlv"], cap)
        self.assertEqual(models[5174]["em_maxlv"], research_data.panels["5174"]["maxLevel"])
        self.assertEqual(labels(8716)[:2], ["銅たぬき除け鉄鍋LV1", "銀たぬき除け鉄鍋LV1"])
        self.assertEqual(restore_character_reference.restore(self.path), [])

    def test_shiny_skill_slots_preserve_reports_and_fill_only_gaps(self):
        restore_fc2.restore(self.path, commit=True)
        with connect(self.path) as db, db:
            ids = {name: key for name, key, desc in db.execute("SELECT name,id,description FROM skills")
                   if not desc.startswith("【生成】")}
            db.execute("UPDATE character_skills JOIN character_models USING(id) SET skill_1=%s,skill_2=%s,skill_3=%s,skill_4=%s "
                       "WHERE model_id=23", (ids["斥候の達人LV1"], ids["斥候の達人LV3"],
                                             ids["戦術の達人LV3"], ids[""]))
            db.execute("UPDATE character_skills JOIN character_models USING(id) SET skill_2=%s,skill_3=%s,skill_4=%s "
                       "WHERE model_id=252", (ids[""], ids[""], ids[""]))
        preview = restore_character_reference.restore(self.path)
        self.assertIn(252, preview)
        self.assertEqual(preview, restore_character_reference.restore(self.path, commit=True))
        with connect(self.path) as db:
            skills = {key: (name, kind) for key, name, kind in db.execute(
                "SELECT id,name,em_cnattypeid FROM skills JOIN skill_effects USING(id)")}
            slots = db.execute("SELECT skill_1,skill_2,skill_3,skill_4 FROM character_skills JOIN character_models USING(id) "
                               "WHERE model_id=252").fetchone()
            self.assertEqual([skills[k][0] for k in slots],
                             ["斥候の達人LV1", "斥候の達人LV4", "戦術の達人LV4", ""])
            self.assertEqual(skills[slots[1]][1], skills[ids["斥候の達人LV3"]][1])
            self.assertEqual(slots[2], ids["戦術の達人LV4"])
        self.assertEqual(restore_character_reference.restore(self.path), [])
        # A manually selected skill can also be in the bundled catalog or
        # match another position's generated default.
        with connect(self.path) as db, db:
            manual = (ids["戦術の達人LV3"], ids["ブロック減少無効"])
            db.execute("UPDATE character_skills JOIN character_models USING(id) SET skill_2=%s,skill_3=%s WHERE model_id=252", manual)
        self.assertEqual(restore_character_reference.restore(self.path, commit=True), [])
        with connect(self.path) as db:
            stored = db.execute("SELECT skill_2,skill_3 FROM character_skills JOIN character_models USING(id) WHERE model_id=252")
            self.assertEqual(tuple(stored.fetchone()), manual)

    def test_reject_ambiguous_portrait_before_import(self):
        with connect(self.path) as db, db:
            db.execute("UPDATE character_models SET model_id=2 WHERE id=1")
        before = definition_fixtures.read(self.path)
        with self.assertRaisesRegex(ValueError, "inconsistent model"):
            restore_character_reference.restore(self.path, commit=True)
        self.assertEqual(definition_fixtures.read(self.path), before)
