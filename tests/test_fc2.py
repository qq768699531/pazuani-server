from database.core import connect
from tests.mysql_instance import seed_db, test_db
from fractions import Fraction
import json
import statistics
from pathlib import Path
import tempfile
import unittest

from game.character_sources import research_data
from game.domain.character_sources import CharacterSources
from game import character_collection
from game import character_definitions
from game import character_evolution
from game import character_growth
from game import character_inventory
from game import character_synthesis
import database.character
from database import definitions, wallet
from game import game_views
from game import play_actions
from game import puzzle_rules
from game import restore_characters
from game import skill_research
from tools import audit_characters, build_awakening_rules, restore_fc2
from . import fixtures


class Fc2Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = test_db(self.root)

    def test_evidence_requires_printed_number_and_unique_reviewed_model(self):
        rows = research_data.fc2
        reviewed = restore_fc2.reviewed(rows)
        self.assertEqual(len(rows), 1047)
        self.assertEqual(len({r.get("wikiNumber", r["number"]) for r in rows}), 1025)
        self.assertEqual(len(reviewed), 1012)
        self.assertTrue(all(r["pages"] and not any(".png" in s or ".jpg" in s for s in r["pages"])
                            for r in rows))
        for invalid in ("", "別人"):
            with self.assertRaises(ValueError):
                restore_fc2.reviewed([dict(reviewed[116], name=invalid)])
        self.assertEqual(reviewed[141]["number"], 121)
        self.assertEqual(reviewed[164]["number"], 144)
        self.assertEqual(reviewed[164]["materials"].count("魔の神酒"), 2)
        self.assertEqual(reviewed[142]["maxLevel"], 55)
        self.assertEqual([reviewed[m]["number"] for m in (1203, 1207, 1369, 1045, 1616)],
                         [917, 921, None, 1097, 1395])
        self.assertEqual({m: r["wikiNumber"] for m, r in reviewed.items() if r.get("superseded")},
                         {5029: 904, 1369: 1097, 5036: 1121, 5053: 1439, 2331: 1824})
        with self.assertRaises(ValueError):
            restore_fc2.reviewed([dict(reviewed[5029], number=904)])
        self.assertTrue(all(r.get("basis") != "name" for r in rows))
        self.assertTrue(all("model" not in r for r in rows if r.get("ambiguous")))
        self.assertEqual(restore_fc2.reviewed([{"number": 12, "image": "face121.png"}]), {})
        with self.assertRaises(ValueError):
            restore_fc2.reviewed([reviewed[141], dict(reviewed[141], model=123)])
        with self.assertRaises(ValueError):
            restore_fc2.reviewed([reviewed[141], dict(reviewed[141], number=123)])

    def test_preview_apply_and_replay_without_a_user_database(self):
        # The shipped campaign already has the correct cost for this general.
        # Give the importer a real discrepancy to preview and then repair.
        with connect(self.db) as db, db:
            db.execute("UPDATE character_parameters SET cost=1 WHERE id=164")
        before = definitions.read(self.db)
        preview = restore_fc2.restore(self.db)
        self.assertEqual(before, definitions.read(self.db))
        self.assertIn(164, preview)
        self.assertEqual(preview, restore_fc2.restore(self.db, commit=True))
        self.assertEqual(restore_fc2.restore(self.db), [])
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
        unit = character_definitions.stock_character(catalog, 164, 0, db=self.db)
        saved = character_inventory._encode_character(unit)
        self.assertTrue(set(saved["param"]).isdisjoint(puzzle_rules.AWAKE_THRESHOLDS))
        self.assertEqual(unit["param"]["awake_skill_1"], 12)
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
        paths = test_db(self.root)
        restore_characters.restore(paths, commit=True)
        restore_fc2.restore(self.db, commit=True)
        catalog = character_definitions.load(paths)
        self.assertEqual([catalog[k]["collection_no"] for k in (5004, 5005, 5006, 791)], [732, 733, 734, 742])
        self.assertFalse(any(r["defects"] for r in audit_characters.catalog(self.db)))
        self.assertEqual(catalog[1045]["collection_no"], 1097)
        self.assertEqual(catalog[1207]["collection_no"], 921)
        self.assertEqual(restore_fc2.restore(self.db), [])

    def test_portrait_sources_restore_all_forms_without_copying_identity(self):
        from game.admin.avatars import CROPS

        matches = {model: row for model, row, _ in research_data.portrait_evidence()}
        self.assertEqual(len(matches), 128)
        self.assertEqual(matches.keys(), CROPS.keys())
        self.assertTrue(all("number" not in r and "model" not in r for r in matches.values()))
        with connect(self.db) as db, db:
            original = db.execute("SELECT id,model_id,collection_no FROM characters ORDER BY id").fetchall()
            db.execute("UPDATE characters SET collection_visible=0 WHERE model_id=10006")
        before = definitions.read(self.db)
        self.assertEqual(restore_fc2.restore(self.db, portraits_only=True), sorted(matches))
        self.assertEqual(definitions.read(self.db), before)
        self.assertEqual(restore_fc2.restore(self.db, portraits_only=True, commit=True), sorted(matches))
        self.assertEqual(restore_fc2.restore(self.db, portraits_only=True), [])
        with connect(self.db) as db:
            self.assertEqual(db.execute("SELECT id,model_id,collection_no FROM characters ORDER BY id").fetchall(),
                             original)
        cards = {r["model_id"]: r for r in character_definitions.load(self.db).values()}
        self.assertEqual(cards[5004]["name"], "Character 5004")
        for model, row in matches.items():
            card = cards[model]
            self.assertEqual(card["name"], row["name"])
            param = card["param"]
            self.assertEqual(param["book_no"], card["collection_no"])
            for field, column in restore_fc2.STATS.items():
                if field in row:
                    self.assertEqual(param[column], row[field], (model, field))
            for i, label in restore_fc2.slots(row):
                self.assertEqual(param[character_definitions.SKILLS[i]]["em_cnatname"], label)
        self.assertEqual(cards[10006]["param"]["awake_skill_1"], 99)
        self.assertEqual(cards[10022]["param"]["awake_skill_3"], 99)
        self.assertEqual(cards[10075]["param"]["em_spat"]["em_spatname"], "なし")
        self.assertEqual(cards[5046]["star_id"], 0)
        self.assertNotIn("skills", matches[5046])
        for model, row in matches.items():
            if "mirrored" not in row:
                self.assertEqual(cards[model]["star_id"], 0)
                for slot in character_definitions.SKILLS:
                    self.assertEqual(cards[model]["param"][slot]["em_cnatname"], "")
        self.assertNotIn("cost", matches[10008])  # FC2 sources disagree.
        self.assertFalse(any(row["defects"] for row in audit_characters.catalog(self.db)))

    def test_portraits_preserve_manual_edits_and_ambiguous_associations(self):
        with connect(self.db) as db, db:
            db.execute("UPDATE characters SET name='自选名' WHERE id=10000")
            db.execute("UPDATE character_parameters SET em_name='自选名' WHERE id=10000")
            db.execute("UPDATE character_parameters SET cost=77 WHERE id=10001")
            db.execute("UPDATE characters SET model_id=10002 WHERE id=10003")
            db.execute("UPDATE character_parameters SET model_id=10002 WHERE id=10003")
        changed = restore_fc2.restore(self.db, portraits_only=True, commit=True)
        self.assertEqual(len(changed), 124)
        self.assertTrue(set(changed).isdisjoint(range(10000, 10004)))
        cards = character_definitions.load(self.db)
        self.assertEqual(cards[10000]["name"], "自选名")
        self.assertEqual(cards[10001]["param"]["cost"], 77)

    def test_unnumbered_growth_conflict_identifies_model_and_rolls_back(self):
        from unittest.mock import patch
        source = [(10000, dict(name="第一名"), []), (10001, dict(name="第二名", hp=500, maxHp=100), [])]
        before = definitions.read(self.db)
        with patch.object(CharacterSources, "portrait_evidence", return_value=source):
            with self.assertRaisesRegex(ValueError, "model 10001"):
                restore_fc2.restore(self.db, portraits_only=True, commit=True)
        self.assertEqual(definitions.read(self.db), before)

    def test_book_numbers_and_all_reported_slots_survive_import(self):
        rows = research_data.fc2
        with connect(self.db) as db, db:
            identities = list(db.execute("SELECT id,model_id FROM characters ORDER BY id"))
            columns = {r[0] for r in db.execute("SHOW COLUMNS FROM character_parameters")}
            self.assertTrue(columns.isdisjoint(puzzle_rules.AWAKE_THRESHOLDS))
        self.assertEqual(build_awakening_rules.build(),
                         json.loads(build_awakening_rules.OUTPUT.read_text(encoding="utf-8")))
        restore_fc2.restore(self.db, commit=True)
        with connect(self.db) as db:
            self.assertEqual(list(db.execute("SELECT id,model_id FROM characters ORDER BY id")), identities)
        catalog = {r["collection_no"]: r for r in character_definitions.load(self.db).values()}
        by_model = {card["model_id"]: card for card in catalog.values()}
        for source in ("icons", "screen_matches"):
            for number, link in getattr(research_data, source).items():
                card = catalog[int(number)]
                self.assertEqual(card["model_id"], link["model"], (source, number))
                if link.get("name"):
                    self.assertEqual(card["name"], link["name"], (source, number))
        for number, model in ((155, 175), (179, 237), (207, 140), (237, 270), (309, 342), (329, 382),
                              (342, 249), (379, 366), (382, 369), (425, 469), (824, 5023), (904, 1032),
                              (917, 1203), (921, 1207), (937, 1175), (1097, 1045), (1098, 1046),
                              (1121, 1217), (1439, 1627), (1519, 1603), (1824, 2337), (4016, 4710),
                              (813, 5026), (1093, 1263), (1353, 1503), (1535, 1624), (1636, 1754),
                              (1706, 2030), (1712, 2008), (1789, 2296), (1795, 2278), (1813, 2340),
                              (1814, 2341), (1817, 2345), (1819, 2346), (1823, 2330), (1829, 2336),
                              (1835, 892), (1836, 893), (1837, 894), (1838, 895), (1851, 896),
                              (1956, 1338), (2179, 2524), (2251, 2669)):
            self.assertEqual(catalog[number]["model_id"], model)
        self.assertEqual(catalog[209]["param"]["em_spat"]["em_spatname"], "なし")
        self.assertEqual((catalog[2303]["model_id"], catalog[2303]["star_level"]), (2327, 7))
        self.assertEqual(catalog[2303]["name"], "柿崎景家")
        self.assertEqual(catalog[1806]["name"], "和泉守・柿崎景家")
        self.assertEqual(catalog[1806]["star_level"], 6)
        self.assertEqual(catalog[1813]["param"]["em_cnat2"]["em_cnatname"], "浅井のクリスマス祭りLV1")
        self.assertEqual(catalog[1814]["param"]["em_cnat2"]["em_cnatname"], "したたかな聖母たちLV1")
        self.assertEqual(catalog[425]["name"], "柳生石舟斎＋")
        self.assertEqual(catalog[425]["param"]["em_hpmax"], 1540)
        self.assertEqual(catalog[155]["param"]["em_cnat2"]["em_cnatname"], "登用の達人LV1")
        p = catalog[207]["param"]
        self.assertEqual((p["em_cnat2"]["em_cnatname"], p["awake_skill_1"]), ("鋼鉄の槍LV2", 0))
        self.assertEqual(p["em_cnat2"]["em_cnat_red"], 0.07)
        self.assertEqual((p["em_hpmini"], p["em_atmini"], p["em_remini"]), (659, 224, 61))
        p = catalog[145]["param"]
        self.assertEqual([p[k] for k in puzzle_rules.AWAKE_THRESHOLDS], [10, 30, 0])
        self.assertEqual(puzzle_rules.active_skills(p, 10)[1]["em_cnatname"], "地獄の劫火LV1")
        self.assertEqual(puzzle_rules.active_skills(p, 30)[1]["em_cnatname"], "地獄の劫火LV2")
        self.assertEqual(catalog[528]["param"]["em_cnat3"]["em_cnatname"], "鋼鉄の槍LV4")
        self.assertEqual(catalog[490]["param"]["em_cnat"]["em_cnatname"], "氷の召喚LV2")
        ordinary = total = unbound = 0
        for row in rows:
            if row.get("ambiguous"):
                continue
            if row.get("superseded"):
                card = by_model[row["model"]]
                self.assertIsNone(row["number"])
                self.assertNotEqual(card["collection_no"], row["wikiNumber"])
            else:
                card = catalog[row["number"]]
            self.assertTrue(row["name"].strip(), row["number"])
            self.assertEqual(card["name"], row["name"])
            if "model" in row:
                self.assertEqual(card["model_id"], row["model"])
            else:
                unbound += 1
            param = card["param"]
            for key, column in restore_fc2.STATS.items():
                if key in row:
                    self.assertEqual(param[column], row[key], (row["number"], key))
            for i, value in enumerate(row.get("skills", [])):
                if not value:
                    continue
                label, _, threshold = value.partition(" [+")
                field = character_definitions.SKILLS[i]
                self.assertEqual(param[field]["em_cnatname"], label, (row["number"], i))
                index, _ = skill_research.lookup(label)
                self.assertIsNotNone(index, label)
                self.assertEqual(param[field]["em_cnattypeid"], index + 1, label)
                if threshold:
                    self.assertEqual(param[f"awake_skill_{i}"], int(threshold[:-1]))
                ordinary += int(i == 0)
                total += bool(i)
        self.assertEqual((ordinary, total, unbound), (885, 842, 10))

    def test_multiple_color_flags_do_not_use_the_first_color_as_a_single_flag(self):
        for name, targets in (("嵐聖魔の旗印LV9", "嵐・聖・魔"), ("炎・嵐・魔の旗印LV1", "炎・嵐・魔")):
            skill = restore_fc2.ability(name, {})
            self.assertIn(targets, skill["description"])
            values = restore_characters.skill_effect(skill)
            self.assertEqual(values.pop("em_cnattypeid"), 2)
            self.assertFalse(any(values.values()))

    def test_wiki_names_replace_placeholders_and_reimport_keeps_the_editors_choice(self):
        rows = research_data.fc2
        options = {r["number"]: r["nameOptions"] for r in rows if r.get("nameOptions")}
        self.assertEqual(options[576][0], "新選組・土方歳三＋")
        self.assertEqual(options[116], ["無幻果心居士", "幻聖果心居士"])
        self.assertEqual(options[312], ["無幻果心居士＋", "幻聖果心居士＋"])
        self.assertEqual(set(options), {116, 312, 576, 594, 654, 678, 682, 897, 1095, 1458, 1615, 1623, 1795, 1796})
        restore_fc2.restore(self.db, commit=True)
        with connect(self.db) as db, db:
            names = {no: (name, param) for no, name, param in db.execute("""
                SELECT c.collection_no,c.name,p.em_name FROM characters c
                JOIN character_parameters p ON p.id=c.id AND p.book_no=c.collection_no
            """)}
            for number, choices in options.items():
                expected = "幻聖果心居士" if number == 116 else choices[0]
                self.assertEqual(names[number], (expected, expected), number)
            db.execute("UPDATE characters SET name='無幻果心居士' WHERE collection_no=116")
            db.execute("UPDATE character_parameters SET em_name='無幻果心居士' WHERE book_no=116")
        self.assertEqual(restore_fc2.restore(self.db, commit=True), [])
        catalog = character_definitions.load(self.db)
        self.assertEqual(catalog[116]["name"], "無幻果心居士")
        self.assertEqual(character_evolution.routes(catalog)[115], 116)

    def test_growth_estimates_are_reproducible_and_never_override_reports(self):
        rows = research_data.fc2
        # Growth samples refer to the original Wiki tables, even when a screenshot corrected a No.
        books = {r.get("wikiNumber", r["number"]): r for r in rows}
        models = restore_fc2.reviewed(rows)
        for model, record in character_growth.ESTIMATES.items():
            row = models[int(model)]
            samples = [books[n] for n in record["samples"]]
            for low, high, _, _ in character_growth.PAIRS:
                values = record["values"]
                if high not in values and low not in values:
                    continue
                ratio = statistics.median(Fraction(r[high], r[low]) for r in samples)
                if high in values:
                    self.assertEqual(values[high], round(row[low] * ratio))
                else:
                    self.assertEqual(values[low], round(row[high] / ratio))
        self.assertEqual(character_growth.with_estimates(dict(models[14], maxHp=999))["maxHp"], 999)

    def test_conflict_rolls_back_the_entire_import(self):
        with connect(self.db) as db, db:
            # The seed now already assigns No.740 to the silver raccoon.
            # Reproduce the conflicting manual edit on a different model.
            db.execute("UPDATE characters SET collection_no=-1 WHERE id=789")
            db.execute("UPDATE characters SET collection_no=740 WHERE id=797")
            db.execute("UPDATE characters SET collection_no=732 WHERE id=789")
            db.execute("UPDATE character_parameters SET book_no=732 WHERE id=789")
            db.execute("UPDATE character_parameters SET book_no=740 WHERE id=797")
            db.execute("UPDATE characters SET name='Edited' WHERE collection_no=740")
            db.execute("UPDATE character_parameters SET em_name='Edited' WHERE book_no=740")
        before = definitions.read(self.db)
        with self.assertRaisesRegex(ValueError, "collection No.740"):
            restore_fc2.restore(self.db, commit=True)
        self.assertEqual(before, definitions.read(self.db))
        self.assertEqual(list(restore_fc2.slots(dict(number=2, skills=["A", "B [+25]", "C", "D [+20]"]))),
                         [(0, "A"), (1, "B"), (2, "C"), (3, "D")])

    def test_new_game_awakening_uses_real_character_keys_and_preserves_discovery(self):
        paths = test_db(self.root)
        with connect(self.db) as db, db:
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
            character_inventory.grant(paths, "new", character_definitions.stock_character(catalog, key, db=seed_db()))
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
        paths = test_db(self.root)
        restore_fc2.restore(self.db, commit=True)
        fixtures.create_saves(paths, [("new", 1)])
        character_inventory.initialize(paths)
        wallet.initialize_wallets(paths)
        fixtures.insert_wallet(paths, "new", 100000, 0)
        catalog = character_definitions.load(paths)
        routes = character_evolution.routes(catalog)
        self.assertEqual(len(routes), 231)
        books = {catalog[k]["collection_no"]: catalog[v]["collection_no"] for k, v in routes.items()}
        for source, target in ((115, 116), (423, 897), (574, 575), (575, 576), (594, 595), (677, 678), (681, 682)):
            self.assertEqual(books[source], target)
        self.assertNotIn(115, character_evolution.routes({**catalog, 116: dict(catalog[116], name="別人")}))
        self.assertEqual([routes[k] for k in (1, 2, 3)], [2, 3, 4])
        self.assertNotIn(4, routes)
        self.assertNotIn(3, character_evolution.routes({**catalog, 4: dict(catalog[4], model_id=42)}))
        rules = character_synthesis.load_rules(self.db)
        for stars, level, expected in ((3, 11, 3), (4, 1, 0), (5, 0, 0), (5, 1, 1),
                                       (5, 81, 40), (6, 1, 1), (6, 40, 30), (6, 99, 74)):
            result = character_evolution.awakening(dict(star_level=stars), catalog[4], level, rules)
            self.assertEqual(result["lv"], expected)
        for sn, level in ((0, 1), (1, 40)):
            unit = character_definitions.stock_character(catalog, 3, sn, db=seed_db())
            if sn == 1:
                unit["lv"] = unit["param"]["em_maxlv"]
            unit["awake_param"]["lv"] = level
            character_inventory.grant(paths, "new", unit)
        self.assertEqual(game_views.handle(paths, "new", "evo_chara", {}, catalog, True),
                         {"em_id_array": [{"em_id": 3}]})
        for key, name, icon, count in ((1005, "炎の魂", 10, 2), (1006, "炎の印籠", 11, 2),
                                       (1007, "炎の神酒", 12, 1)):
            fixtures.insert_evolution_item(paths, "new", key, count, 123, (1, icon, 1, 0, name, ""))
        preview = play_actions.handle(paths, "new", "evo_chara_id", dict(em_id=3, awake_lv=40), catalog)
        self.assertEqual((preview["evo_chara_id"], preview["awake_param"]["lv"]), (4, 20))
        self.assertEqual(catalog[4]["awake_param"]["lv"], 0)
        ingredients = [1005, 1005, 1006, 1006, 1007]
        self.assertEqual([m["item_id"] for m in preview["material_array"]], ingredients)
        items = [dict(item_type=2, item_id=i, item_sn=-1) for i in ingredients]
        data = dict(src_id=3, src_sn=1, dst_id=4, awake_lv=99, material_array=json.dumps(items))
        with self.assertRaisesRegex(ValueError, "serialized array"):
            play_actions.handle(paths, "new", "evo_compo", dict(data, material_array=items), catalog)
        with self.assertRaises(ValueError):
            play_actions.handle(paths, "new", "evo_compo", dict(data, dst_id=8), catalog)
        with self.assertRaises(ValueError):
            play_actions.handle(paths, "new", "evo_compo",
                                dict(data, material_array=json.dumps([dict(item_type=1, item_id=3, item_sn=9)])),
                                catalog)
        with self.assertRaisesRegex(ValueError, "maximum level"):
            play_actions.handle(paths, "new", "evo_compo",
                                dict(data, src_sn=0, material_array=json.dumps([dict(item_type=1, item_id=3, item_sn=1)])),
                                catalog)
        play_actions.handle(paths, "new", "evo_compo", data, catalog)
        with database.character.character_inventory_transaction(paths) as tx:
            self.assertIsNone(tx.synthesis_character("new", 3, 1))
            self.assertIsNotNone(tx.synthesis_character("new", 3, 0))
            evolved = tx.synthesis_character("new", 4, 0)
            self.assertEqual(evolved["awake_param"], preview["awake_param"])
            self.assertTrue(set(evolved["param"]).isdisjoint(puzzle_rules.AWAKE_THRESHOLDS))
            self.assertEqual(len(evolved["skill"]), 2)
            self.assertEqual(tx.wallet_balance("new")[0], 99900)
        entries = character_collection.from_ids(*database.character.collection_state(paths, "new"), catalog)
        self.assertEqual([(r["collection_no"], r["got_flag"], r["find_flag"]) for r in entries["chara_array"]],
                         [(3, True, True), (4, True, True)])
