import tempfile
import unittest

from tests import definition_fixtures, inventory_fixtures, player_fixtures
from tools import skill_presets
from database.core import connect
from tests.mysql_instance import seed_db, test_db
from game import definition_edits as admin_database
from game import character_definitions
from game import character_inventory
from game import character_synthesis
import database
from database import definitions as definition_database, tables
from . import fixtures


class AdminDatabaseTests(unittest.TestCase):
    def test_model_rules_match_after_admin_publish_and_reload(self):
        with connect(self.path) as db, db:
            db.execute("UPDATE character_appearances SET unlock_level=12 WHERE model_id=5102")
            db.execute("UPDATE battle_profiles SET hp=17 WHERE model_id=21")
            db.execute("REPLACE INTO awakening_rules SELECT 'book',1,1,s.name,25 "
                       "FROM skills s JOIN character_skills c ON s.id=c.skill_2 WHERE c.id=1")
        form = admin_database.character_detail(self.path, 1, form=True)
        published, _ = admin_database.update_character_form(
            self.path, 1, {"awake_model_id": "2"}, form["form_revision"])
        for catalog in (published, character_definitions.load(self.path)):
            self.assertEqual(catalog[1]["param"]["awake_skill_1"], 25)
            self.assertEqual(catalog[21]["battle_profile"]["hp"], 17)
            for level, expected in ((11, 0), (12, 5103)):
                awake = {"lv": level}
                character_definitions.project_awake_model(awake, catalog[5102])
                self.assertEqual(awake["awake_model_id"], expected)

    def test_form_saves_appearance_fields_independently_of_identity_and_skills(self):
        with connect(self.path) as db:
            models = db.execute("SELECT model_id,awake_model_id,costume_model_id FROM character_models "
                                "WHERE id=1").fetchone()
            skills = db.execute("SELECT * FROM character_skills WHERE id=1").fetchone()
        self.assertEqual(models[0], 1)
        form = admin_database.character_detail(self.path, 1, form=True)
        changes = {"awake_model_id": "2", "costume_model_id": "3"}
        admin_database.update_character_form(self.path, 1, changes, form["form_revision"])
        detail = admin_database.character_detail(self.path, 1)
        self.assertEqual((detail["model_id"], detail["awake_model_id"], detail["costume_model_id"]), (1, 2, 3))
        edited = admin_database.character_detail(self.path, 1, form=True)
        self.assertEqual({key: edited[key] for key in changes}, changes)
        self.assertNotEqual(edited["form_revision"], form["form_revision"])
        admin_database.update_character_form(self.path, 1, {"costume_model_id": None}, edited["form_revision"])
        reloaded = character_definitions.load(self.path)[1]
        self.assertEqual(reloaded["awake_param"]["awake_model_id"], 2)
        self.assertIsNone(reloaded["costume_model_id"])
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT * FROM character_skills WHERE id=1").fetchone(), skills)

    def test_event_names_stars_and_client_symbols(self):
        catalog = character_definitions.load(self.path)
        self.assertEqual(catalog[162]["param"]["em_name"], "吉法師")
        for identifier, level in ((2966, 5), (2967, 6), (2968, 7), (3302, 4), (3402, 4)):
            row = catalog[identifier]
            self.assertEqual(row["star_level"], level)
            self.assertEqual(row["param"]["rarity_id"], row["star_id"])
        symbols = admin_database.skill_library(self.path)["client_symbols"]
        self.assertEqual(set(symbols["PuzzleSkillType"]), set(range(127)))
        self.assertEqual(set(symbols["PuzzleSpecialType"]), set(range(20)))
        self.assertEqual(set(symbols["EmSpatid"]), set(range(1, 101)))
        self.assertEqual(symbols["GlobalWork.CharaAttr"][0], "FLAME")
        self.assertEqual(symbols["PuzzleSkillType"][55], "MASS_UP_INVALID")
        self.assertEqual(symbols["EmSpatid"][100], "TENTOTU_MAGIC")

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = test_db(self.directory.name)

    def test_reviewed_artwork_only_changes_untouched_templates(self):
        from tools import restore_characters
        from database import core

        with core.connect(self.path) as db:
            db.execute("UPDATE characters SET name='edited' WHERE id=7337")
            db.commit()
        approved = restore_characters.research_data.atlas.copy()
        preview = restore_characters.restore(self.path, artwork=True)
        self.assertEqual(restore_characters.research_data.atlas, approved)
        self.assertNotIn(7337, preview)
        self.assertNotIn(3904, preview)  # provisional name
        self.assertNotIn(3578, preview)  # already named
        self.assertIn(7306, preview)
        self.assertEqual(character_definitions.load(self.path)[7306]["name"], "Character 7306")
        self.assertEqual(restore_characters.restore(self.path, artwork=True, commit=True), preview)
        catalog = character_definitions.load(self.path)
        self.assertEqual(catalog[7337]["name"], "edited")
        self.assertEqual(catalog[7306]["name"], "浴衣で散歩・細川夫婦")
        self.assertEqual(catalog[7306]["param"]["em_attribute"], 4)
        self.assertEqual(restore_characters.restore(self.path, artwork=True), [])

    def test_reviewed_artwork_preserves_quest_number_and_skills(self):
        from tools import restore_characters

        restore_characters.restore(self.path, commit=True)
        before = character_definitions.load(self.path)
        changed = restore_characters.restore(self.path, artwork=True, commit=True)
        after = character_definitions.load(self.path)
        for key, model, number in ((7476, 7463, 4826), (7264, 7461, 4626)):
            self.assertIn(model, changed)
            self.assertEqual(after[key]["collection_no"], number)
            self.assertEqual(after[key]["model_id"], model)
            self.assertEqual(after[model]["model_id"], key)
            self.assertEqual(after[key]["param"], dict(before[key]["param"], model_id=model))
            self.assertEqual(after[key]["name"], before[key]["name"])
        for key, model, cost, hp in ((8460, 8272, 23, 3071), (8461, 8273, 24, 2758),
                                     (8848, 8994, 25, 2744), (8853, 8998, 24, 2720)):
            self.assertEqual(after[key]["model_id"], model)
            self.assertEqual(after[key]["star_level"], 6)
            self.assertEqual(after[key]["param"]["cost"], cost)
            self.assertEqual(after[key]["param"]["em_hpmax"], hp)
        self.assertEqual(restore_characters.restore(self.path, artwork=True), [])

    def test_resource_choices_and_special_link(self):
        from types import SimpleNamespace
        from admin import resources
        from resources.resource_catalog import ROOT_PATH

        prefix = ROOT_PATH + "/Android/UI/img_character/texture_char/No_"
        catalog = SimpleNamespace(files={prefix + name for name in (
            "2147483647.assetbundle", "2147483647.assetbundle/../other", "2147483648.assetbundle")})
        page = resources.choices(self.path, catalog, "kind=model&q=214748364")
        self.assertEqual(page["items"], [{"id": 2147483647, "selectable": False, "images": ["portrait"]}])
        for query in ("kind=model&q=../", "kind=model&page=0", "kind=skill", "kind=model&kind=special"):
            with self.assertRaises(ValueError):
                resources.choices(self.path, catalog, query)
        self.assertEqual(resources.choices(self.path, catalog, "kind=special")["total"], 20)
        effect = next(e for e in admin_database.skill_library(self.path)["effects"]
                      if e["kind"] == "special" and e["values"]["em_geo"] != "20")
        args = self.path, effect["id"], "special"
        with self.assertRaises(ValueError):
            admin_database.update_skill_effect(*args, {"em_geo": "21"}, effect["revision"])
        admin_database.update_skill_effect(*args, {"em_geo": "20"}, effect["revision"])
        saved = next(e for e in admin_database.skill_library(self.path)["effects"] if e["id"] == effect["id"])
        self.assertEqual(saved["values"], {**effect["values"], "em_geo": "20"})

    def test_character_list_pages_ten_at_a_time_without_truncating(self):
        first = admin_database.list_characters(self.path, "", 1)
        self.assertEqual(first["page_size"], 10)
        self.assertEqual(len(first["characters"]), 10)
        self.assertGreater(first["total"], 10)
        second = admin_database.list_characters(self.path, "", 2)
        self.assertEqual([row["id"] for row in first["characters"]], list(range(1, 11)))
        self.assertEqual([row["id"] for row in second["characters"]], list(range(11, 21)))
        last_page = (first["total"] + first["page_size"] - 1) // first["page_size"]
        last = admin_database.list_characters(self.path, "", last_page)
        self.assertEqual(len(last["characters"]), first["total"] - (last_page - 1) * first["page_size"])
        self.assertEqual(admin_database.list_characters(self.path, "1", 1)["characters"][0]["id"], 1)

    def test_single_character_snapshot_and_list_revision(self):
        with connect(self.path) as db:
            db.execute("INSERT INTO character_grace_capabilities (char_id,max_slots) VALUES (%s,%s) "
                       "ON DUPLICATE KEY UPDATE max_slots=2", (1, 2))
            db.commit()
            records, indexes = definition_database.read_connection(db, character_id=1)
            for i in (0, 1, 5):
                self.assertEqual([row["id"] for row in records[i]], [1])
            self.assertTrue(indexes["skill"])
        page = admin_database.list_characters(self.path, "", 1)
        from unittest.mock import patch
        from game import skill_definitions
        for row in page["characters"][:2]:
            with patch.object(skill_definitions, "parse", wraps=skill_definitions.parse) as parse:
                detail = admin_database.character_detail(self.path, row["id"])
                parse.assert_called_once()
            self.assertEqual(row["revision"], detail["revision"])
        with self.assertRaises(LookupError):
            admin_database.character_detail(self.path, 2147483647)

    def test_search_detail_and_edit_character(self):
        page = admin_database.list_characters(self.path, "1", 1)
        self.assertEqual(page["characters"][0]["id"], 1)
        self.assertEqual(admin_database.character_detail(self.path, 1)["star_level"], 3)
        before = character_definitions.load(self.path)
        result, _ = admin_database.update_characters(self.path, [
            {"id": 1, "name": "改名", "attribute": 4, "skill_1": 2001},
        ])
        self.assertEqual(result[1]["name"], "改名")
        self.assertEqual(result[1]["param"]["em_name"], "改名")
        self.assertEqual(result[1]["param"]["em_attribute"], 4)
        self.assertEqual(result[1]["param"]["em_cnat"]["em_cnattypeid"], 57)
        self.assertEqual(result[2], before[2])
        self.assertEqual(character_definitions.load(self.path)[1], result[1])

    def test_generated_rates_match_client_operations_and_migrate_once(self):
        from game import puzzle_rules
        from tools import restore_characters as restore

        for index, key in [(0, "red"), (1, "blue"), (3, "yellow"), (4, "leaderat"),
                           (5, "leaderdf"), (6, "friendat")]:
            self.assertEqual(skill_presets.skill_preset(index)["em_cnat_" + key], 0.10)
        up = restore.skill_effect(dict(name="炎聖の召喚", level=2, rates={"炎": None, "聖": 1.15}))
        self.assertEqual([up[k] for k in puzzle_rules.COLOR_FIELDS], [0.1, 0, 0, 0.15, 0])
        hp = restore.skill_effect(dict(name="炎の円陣", level=2, rates={"炎": None}))
        self.assertEqual([hp[k] for k in puzzle_rules.COLOR_FIELDS], [1.1, 1, 1, 1, 1])
        restore.restore(self.path, commit=True)
        with database.core.connect(self.path) as db, db:
            db.execute("UPDATE skill_effects SET em_cnat_leaderat=1.2 WHERE id=(SELECT skill_1 FROM character_skills WHERE id=533)")
            db.execute("UPDATE skill_effects SET em_cnat_leaderat=1.15, em_cnat_ci=9 WHERE id=(SELECT skill_1 FROM character_skills WHERE id=373)")
        self.assertEqual(restore.restore(self.path, correct_rates=True, commit=True), ["戦術の達人LV4"])
        self.assertEqual(restore.restore(self.path, correct_rates=True), [])
        catalog = character_definitions.load(self.path)
        self.assertEqual(catalog[533]["param"]["em_cnat"]["em_cnat_leaderat"], 0.25)
        self.assertEqual(catalog[373]["param"]["em_cnat"]["em_cnat_leaderat"], 1.15)

    def test_kemodrive_screens_follow_models_and_preserve_unreported_fields(self):
        from tools import restore_characters

        # The same portrait can belong to a different character after an artwork exchange.
        with database.core.connect(self.path) as db, db:
            # Fresh definitions already give Tokugawa No.160. Recreate the
            # displaced pair explicitly so restoration still has to swap it.
            db.execute("UPDATE characters SET collection_no=-id WHERE id IN (160,180)")
            db.execute("UPDATE characters SET collection_no=CASE id WHEN 160 THEN 160 ELSE 140 END "
                       "WHERE id IN (160,180)")
            db.execute("UPDATE character_models SET model_id=CASE id WHEN 1045 THEN 1046 ELSE 1045 END "
                       "WHERE id IN (1045, 1046)")
        before = character_definitions.load(self.path)
        preview = restore_characters.restore(self.path)
        self.assertEqual(character_definitions.load(self.path)[180], before[180])
        self.assertEqual(restore_characters.restore(self.path, commit=True), preview)
        self.assertEqual(restore_characters.restore(self.path), [])
        catalog = character_definitions.load(self.path)
        for key, number, displaced, name, stars, attribute in (
            (180, 160, 160, "征夷大将軍・徳川家康", 6, 3),
            (1046, 1097, 1248, "島津家当主・島津貴久", 6, 0),
            (1207, 921, 1063, "剣聖・上泉伊勢守信綱", 7, 1),
            (1616, 1395, 1568, "武振彦命・伊達政宗", 7, 4),
            (3489, 2999, 3751, "月読命", 6, 4),
            (3531, 3042, 3836, "柔道家・嘉納治五郎", 6, 3),
            (4607, None, None, "二の太刀要らず・東郷重位", 7, 3),
            (7092, None, None, "新・遠江守・伊達秀宗", 7, 2),
        ):
            with self.subTest(key=key):
                row = catalog[key]
                param = row["param"]
                self.assertIn(row["model_id"], preview)
                self.assertEqual(row["model_id"], before[key]["model_id"])
                self.assertEqual((row["name"], param["em_name"], row["star_level"], param["em_attribute"]),
                                 (name, name, stars, attribute))
                expected = number or before[key]["collection_no"]
                self.assertEqual((row["collection_no"], param["book_no"]), (expected, expected))
                if displaced:
                    old = before[displaced]
                    vacated = before[key]["collection_no"]
                    self.assertIn(old["model_id"], preview)
                    self.assertEqual(catalog[displaced], dict(old, collection_no=vacated,
                                     param=dict(old["param"], book_no=vacated)))
                    result = admin_database.list_characters(self.path, f"No.{number}", 1)
                    self.assertEqual([c["id"] for c in result["characters"]], [key])
                if key == 180:
                    continue
                for field in ("cost", "em_maxlv", "em_hpmini", "em_hpmax", "em_atmini", "em_atmax",
                              "em_remini", "em_remax", "em_cnat"):
                    self.assertEqual(param[field], before[key]["param"][field])
                self.assertEqual(param["em_spat"]["em_geo"], before[key]["param"]["em_spat"]["em_geo"])
        for key in (1045, 1052, 1213, 8876):
            self.assertEqual(catalog[key], before[key])

    def test_kemodrive_number_conflict_rolls_back(self):
        from tools import restore_characters

        admin_database.update_characters(self.path, [{"id": 1063, "name": "Another character"}])
        before = character_definitions.load(self.path)
        with self.assertRaisesRegex(ValueError, "collection No[.]921"):
            restore_characters.restore(self.path, commit=True)
        after = character_definitions.load(self.path)
        for key in (180, 160, 1063, 1207):
            self.assertEqual(after[key], before[key])

    def test_famitsu_screen_and_evolution_supplement(self):
        from tools import restore_characters as restore

        before = character_definitions.load(self.path)
        restore.restore(self.path, commit=True)
        catalog = character_definitions.load(self.path)
        self.assertEqual(catalog[144], before[144])
        for model, hp, attack, recovery, cost, maximum, level, geo in (
            (141, 550, 242, 180, 13, 30, 1, 13), (142, 978, 597, 217, 17, 55, 2, 13),
            (143, 1788, 1296, 275, 22, 80, 3, 13), (146, 690, 464, 112, 13, 45, 3, 6),
            (152, 1080, 612, 234, 15, 60, 3, 5),
        ):
            p = catalog[model]["param"]
            self.assertEqual((p["em_hpmini"], p["em_atmini"], p["em_remini"], p["cost"], p["em_maxlv"]),
                             (hp, attack, recovery, cost, maximum))
            self.assertEqual(p["em_cnat"]["em_cnatname"], f"訓練の達人LV{level}")
            self.assertEqual(p["em_spat"]["em_geo"], geo)
        self.assertEqual(catalog[539]["star_level"], 6)
        for i, grade in enumerate("銅銀金黒", 788):
            self.assertEqual(catalog[i]["name"], grade + "たぬき")
            self.assertEqual(catalog[i]["star_id"], before[i]["star_id"])
        for stages, geo in (((141, 142, 143, 897), 13), ((148, 149, 150, 898), 11),
                            ((155, 156, 157, 899), 12), ((162, 163, 164, 165), 14),
                            ((170, 171, 172, 173), 5), ((178, 179, 180, 181), 15)):
            for stars, model in enumerate(stages, 4):
                self.assertEqual(catalog[model]["star_level"], stars)
                self.assertEqual(catalog[model]["param"]["em_spat"]["em_geo"], geo)
                expected_no = 160 if model == 180 else before[model]["collection_no"]
                self.assertEqual(catalog[model]["collection_no"], expected_no)
        screen = catalog[164]["param"]
        self.assertEqual(screen["em_name"], "乱世の魔王・織田信長")
        self.assertEqual([screen[k] for k in ("cost", "em_maxlv", "em_hpmax", "em_atmax", "em_remax")],
                         [24, 85, 3638, 2866, 182])
        self.assertEqual(screen["em_hpmini"], before[164]["param"]["em_hpmini"])
        self.assertEqual(catalog[163]["param"]["em_hpmax"], before[163]["param"]["em_hpmax"])
        self.assertEqual(catalog[180]["param"]["cost"], 22)
        self.assertEqual(catalog[180]["param"]["em_maxlv"], before[180]["param"]["em_maxlv"])
        self.assertEqual(screen["em_cnat"]["em_cnat_leaderat"], 0.25)

        with database.core.connect(self.path) as db, db:
            db.execute("UPDATE characters SET star_id=0 WHERE id=373")
            db.execute("UPDATE character_parameters SET cost=17 WHERE id=373")
            db.execute("UPDATE skill_effects SET em_cnat_leaderat=0.2 WHERE id=(SELECT skill_1 FROM character_skills WHERE id=164)")
            skill = dict(name="戦術の達人", level=4, leaderBonus=25, description="総大将の攻撃力を上げる。")
            records, _ = definition_database.read_connection(db)
            restore.add_skills(db, records, [skill])
        self.assertEqual(restore.restore(self.path, commit=True), [373])
        self.assertEqual(restore.restore(self.path), [])
        catalog = character_definitions.load(self.path)
        self.assertEqual(catalog[373]["star_level"], 4)
        self.assertEqual(catalog[373]["param"]["cost"], 12)
        self.assertEqual(catalog[557]["star_level"], 5)
        self.assertEqual(catalog[544]["param"]["em_cnat"]["em_cnat_leaderat"], 0.25)

    def test_famitsu_ranking_matches_artwork_without_renumbering(self):
        from tools import restore_characters

        # Separate the artwork from both the character ID and its book number.
        with database.core.connect(self.path) as db, db:
            db.execute("UPDATE character_models SET model_id=CASE id WHEN 606 THEN 609 ELSE 606 END "
                       "WHERE id IN (606, 609)")
        before = character_definitions.load(self.path)
        restore_characters.restore(self.path, commit=True)
        catalog = character_definitions.load(self.path)
        with database.core.connect(self.path) as db:
            costs = dict(db.execute("SELECT id, cost FROM character_parameters WHERE id BETWEEN 607 AND 612"))
        for key, name, stars, attribute, ability in (
            (609, "柳生十兵衛＋", 4, 0, "火の刀"),
            (607, "柳生十兵衛三厳＋", 5, 0, "火の刀"),
            (608, "新陰流・柳生十兵衛＋", 6, 0, "火の刀"),
            (610, "胤舜＋", 4, 3, "鋼鉄の槍"),
            (611, "宝蔵院胤舜＋", 5, 3, "鋼鉄の槍"),
            (612, "宝蔵院流・胤舜＋", 6, 3, "鋼鉄の槍"),
        ):
            with self.subTest(name=name):
                row = catalog[key]
                param = row["param"]
                self.assertEqual((row["name"], param["em_name"], row["star_level"], param["em_attribute"]),
                                 (name, name, stars, attribute))
                # 排名图没有 Cost，保留 No.564 的独立记录和其余未核实初值。
                expected_cost = 26 if key == 608 else 100
                self.assertEqual((costs[key], param["cost"]), (expected_cost, expected_cost))
                skill = param["em_cnat"]
                self.assertEqual((skill["em_cnatname"], skill["em_cnattypeid"]), (ability, 1))
                for color in restore_characters.COLORS.values():
                    self.assertEqual(skill["em_cnat_" + color], 0)
        boss = catalog[100038]
        self.assertEqual((boss["name"], boss["param"]["em_attribute"]), ("すまきふなっしー", 3))
        self.assertEqual(boss["param"]["em_cnat"], before[100038]["param"]["em_cnat"])
        self.assertEqual(boss["star_id"], before[100038]["star_id"])
        for key in (607, 608, 609, 610, 611, 612, 100038):
            prev, current = before[key], catalog[key]
            for field in ("id", "collection_no", "model_id"):
                self.assertEqual(current[field], prev[field])
            for field in ("book_no", "em_maxlv", "em_hpmini", "em_hpmax", "em_atmini", "em_atmax",
                          "em_remini", "em_remax"):
                self.assertEqual(current["param"][field], prev["param"][field])
            self.assertEqual(current["param"]["em_spat"]["em_geo"], prev["param"]["em_spat"]["em_geo"])
        for key in (606, 613, 732, 733, 5029, 100035, 100036, 100037, 100039):
            self.assertEqual(catalog[key], before[key])

    def test_recovery_blocks_use_integer_percentages_and_preserve_other_colors(self):
        from game import puzzle_rules
        from tools import restore_characters

        for name, wire, pink, colors in (
            ("命の召喚", 4, 15, [0] * 5),
            ("命の休息", 15, 85, [1] * 5),
            ("嵐・命の休息", 15, 85, [1, 1, 0.85, 1, 1]),
            ("炎の休息", 15, 100, [0.85, 1, 1, 1, 1]),
            ("炎の召喚", 4, 0, [0.15, 0, 0, 0, 0]),
        ):
            with self.subTest(name=name):
                effect = restore_characters.skill_effect(dict(name=name, level=3))
                self.assertIs(type(effect["em_cnat_pink"]), int)
                self.assertEqual((effect["em_cnattypeid"], effect["em_cnat_pink"]), (wire, pink))
                self.assertEqual([effect[key] for key in puzzle_rules.COLOR_FIELDS], colors)
        self.assertEqual(skill_presets.skill_preset(14)["em_cnat_pink"], 100)

    def test_independent_skill_levels_and_multiple_colors(self):
        from tools import restore_characters
        from game import puzzle_rules

        mixed = {"name": "氷嵐聖の休息", "level": 3, "rates": {"氷": 0.7, "嵐": 0.8, "聖": 0.9}}
        fields = restore_characters.skill_effect(mixed)
        self.assertEqual([fields["em_cnat_" + color] for color in restore_characters.COLORS.values()],
                         [1, 0.7, 0.8, 0.9, 1])
        mixed["rates"]["嵐"] = None
        fit = restore_characters.skill_effect(mixed)
        self.assertEqual((fit["em_cnattypeid"], fit["em_cnat_blue"], fit["em_cnat_green"],
                          fit["em_cnat_yellow"]), (15, 0.7, 0.85, 0.9))
        mixed["level"] = None
        ungraded = restore_characters.skill_effect(mixed)
        self.assertEqual(ungraded.pop("em_cnattypeid"), 15)
        self.assertFalse(any(ungraded.values()))

        restore_characters.restore(self.path, commit=True)
        choices = admin_database.character_detail(self.path, 801)["skill_choices"]
        ids = {choice["name"]: choice["id"] for choice in choices}
        change = {"id": 801, **{f"skill_{slot}": ids[f"ウォークプラスLV{level}"]
                                for slot, level in enumerate((1, 2, 4), 1)}}
        admin_database.update_characters(self.path, [change])
        detail = admin_database.character_detail(self.path, 801)
        self.assertTrue(set(puzzle_rules.AWAKE_THRESHOLDS).isdisjoint(detail["statistics"]))
        catalog = character_definitions.load(self.path)
        catalog[801]["param"].update(awake_skill_1=10, awake_skill_2=30)
        stock = character_definitions.stock_character(catalog, 801, db=self.path)
        for level, steps in [(0, [1]), (10, [1, 2]), (30, [1, 4])]:
            stock["awake_param"]["lv"] = level
            puzzle_rules.project_skills(stock, catalog[801]["param"])
            self.assertEqual([skill["em_cnat_ci"] for skill in stock["skill"]], steps)

    def test_restore_skips_duplicate_skill_names(self):
        from tools import restore_characters as restore

        restore.restore(self.path, commit=True)

        def snapshot(db):
            return db.execute("""SELECT s.id, s.name, s.description, e.* FROM skills s
                JOIN skill_effects e ON e.id=s.effect_id
                WHERE s.name IN ('背水の陣LV3','背水の陣LV2','闘気・炎LV6') ORDER BY s.id""").fetchall()

        with connect(self.path) as db:
            rows = snapshot(db)
            self.assertCountEqual([row[1] for row in rows],
                                  ["背水の陣LV3"] * 3 + ["背水の陣LV2"] * 2 + ["闘気・炎LV6"] * 2)
            target, = db.execute("""SELECT s.effect_id FROM character_skills c
                JOIN skills s ON s.id=c.skill_1 WHERE c.id=801 AND s.name='背水の陣LV3'""").fetchall()
            self.assertNotIn(target[0], (2475, 3180))
            db.execute("UPDATE skill_effects SET em_cnattypeid=0 WHERE id=%s", target)
            db.commit()
            before = snapshot(db)
            self.assertNotEqual(before, rows)
        self.assertEqual(restore.restore(self.path, types_only=True, commit=True), [])
        with connect(self.path) as db:
            self.assertEqual(snapshot(db), before)

    def test_restore_missing_skill_types(self):
        from tools import restore_characters as restore

        restore.restore(self.path, commit=True)
        with connect(self.path) as db:
            # Isolate the reviewed text-only entries from estimated and generated names.
            self.assertEqual(db.execute("""SELECT id,name FROM skills
                WHERE id IN (2199,2248,2475,3180) ORDER BY id""").fetchall(),
                ((2199, "背水の陣LV2"), (2248, "闘気・炎LV6"), (2475, "背水の陣LV3"), (3180, "背水の陣LV3")))
            db.execute("""UPDATE skills SET name=CONCAT('fixture-',id)
                WHERE id IN (2199,2248,2475,3180)""")
            self.assertEqual(db.execute("""SELECT name FROM skills JOIN skill_effects e
                ON e.id=effect_id WHERE em_cnattypeid=0""").fetchall(), (("",),))
            for name, wire in (("背水の陣LV3", 23), ("背水の陣LV2", 23), ("闘気・炎LV6", 76), ("ウォータームーブ", 110)):
                self.assertEqual(db.execute("""SELECT em_cnattypeid FROM skills JOIN skill_effects e
                    ON e.id=effect_id WHERE name=%s""", (name,)).fetchall(), ((wire,),))
            db.execute("""UPDATE skill_effects SET em_cnattypeid=0 WHERE id IN
                (SELECT effect_id FROM skills WHERE name IN ('背水の陣LV3','背水の陣LV2','闘気・炎LV6'))""")
            db.execute("UPDATE skills SET description='custom' WHERE name='背水の陣LV2'")
            db.execute("""UPDATE skill_effects SET em_cnattypeid=1 WHERE id=
                (SELECT effect_id FROM skills WHERE name='ウォータームーブ')""")
            db.execute("""UPDATE skill_effects SET em_cnat_ci=9 WHERE id=
                (SELECT effect_id FROM skills WHERE name='闘気・炎LV6')""")
            db.commit()
        changed = ["背水の陣LV3", "ウォータームーブ"]
        self.assertCountEqual(restore.restore(self.path, types_only=True), changed)
        self.assertCountEqual(restore.restore(self.path, types_only=True, commit=True), changed)
        self.assertEqual(restore.restore(self.path, types_only=True), [])
        with connect(self.path) as db:
            self.assertCountEqual(db.execute("""SELECT name,em_cnattypeid FROM skills JOIN skill_effects e
                ON e.id=effect_id WHERE name IN ('背水の陣LV2','闘気・炎LV6','ウォータームーブ')""").fetchall(),
                [("背水の陣LV2", 0), ("闘気・炎LV6", 0), ("ウォータームーブ", 110)])
            self.assertEqual(db.execute("SELECT description FROM skills WHERE name='背水の陣LV2'").fetchall(),
                             (("custom",),))
            self.assertEqual(db.execute("""SELECT em_cnat_ci FROM skills JOIN skill_effects e
                ON e.id=effect_id WHERE name='闘気・炎LV6'""").fetchall(), ((9,),))
        self.assertEqual(character_definitions.load(self.path)[801]["param"]["em_cnat"]["em_cnattypeid"], 23)

    def test_quest_numbers_are_collection_numbers(self):
        from tools import restore_characters
        before = character_definitions.load(self.path)
        admin_database.update_characters(self.path, [{"id": 7340, "name": "Custom"}])
        changed = restore_characters.restore(self.path, commit=True)
        self.assertIn(7340, changed)
        self.assertNotIn(7245, changed)
        self.assertIn(8070, changed)
        catalog = character_definitions.load(self.path)
        self.assertEqual(catalog[7245], before[7245])
        chest = catalog[7340]
        self.assertEqual((chest["collection_no"], chest["model_id"], chest["name"], chest["star_level"]),
                         (4697, 7340, "チュート丸と宝箱", 6))
        self.assertEqual(chest["param"]["book_no"], 4697)
        self.assertEqual(chest["param"]["em_cnat"]["em_cnatname"], "闘気・炎LV6")
        self.assertEqual(chest["param"]["em_cnat2"]["em_cnatname"], "ウォークプラスLV1")
        self.assertEqual(chest["param"]["awake_skill_1"], 30)
        self.assertEqual(catalog[5382], before[5382])
        row = catalog[8070]
        self.assertEqual((row["collection_no"], row["model_id"], row["star_level"], row["name"]),
                         (5382, 8070, 6, "炭鉱夫・龍造寺隆信"))
        param = row["param"]
        self.assertEqual([param[f"awake_skill_{i}"] for i in range(1, 4)], [10, 30, 99])
        self.assertEqual(param["em_cnat"]["em_cnatname"], "ウォークプラスLV1")
        self.assertEqual(param["em_cnat2"]["em_cnatname"], "マグマプロテクションLV3")
        self.assertEqual(param["em_cnat4"]["em_cnattypeid"], 112)
        self.assertEqual(catalog[8350]["param"]["awake_skill_1"], 0)
        result = admin_database.list_characters(self.path, "No.5382", 1)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["characters"][0]["id"], 8070)
        self.assertEqual(admin_database.list_characters(self.path, "No.5382", 1, [8070])["total"], 0)

    def test_research_patch_and_team_cost(self):
        from tools import restore_characters

        before = character_definitions.load(self.path)
        self.assertIn(801, restore_characters.restore(self.path))
        self.assertEqual(character_definitions.load(self.path)[801]["name"], "Character 801")
        admin_database.update_characters(self.path, [{"id": 530, "name": "Custom"}])
        changed = restore_characters.restore(self.path, commit=True)
        self.assertIn(530, changed)
        self.assertIn(5005, changed)
        self.assertEqual(restore_characters.restore(self.path, commit=True), [])
        catalog = character_definitions.load(self.path)
        self.assertEqual(catalog[530]["name"], "甲山の猛虎・飯富虎昌")
        with database.core.connect(self.path) as db, db:
            db.execute("INSERT INTO character_special_overrides (id,geo) VALUES (1,4)")
        self.assertEqual(restore_characters.restore(self.path, commit=True), [1])
        self.assertEqual(character_definitions.load(self.path)[1]["param"]["em_spat"]["em_geo"], 6)
        for model in range(1, 21):
            color, stage = divmod(model - 1, 4)
            param = catalog[model]["param"]
            self.assertEqual((param["em_attribute"], param["cost"], param["em_spat"]["em_geo"]),
                             (color, 3 * (stage + 1), 6))
            skill = param["em_cnat"]
            self.assertEqual(skill["em_cnattypeid"], 1)
            for index, field in enumerate(("red", "blue", "green", "yellow", "purple")):
                self.assertAlmostEqual(skill["em_cnat_" + field], (stage + 1) / 20 if color == index else 0)
            for prefix in ("em_hp", "em_at", "em_re"):
                self.assertGreaterEqual(param[prefix + "max"], param[prefix + "mini"])
        self.assertEqual([catalog[i]["param"]["em_hpmax"] for i in (1, 3, 14, 15)], [281, 1444, 653, 1307])
        self.assertEqual(catalog[5004]["param"]["em_hpmax"], 574)
        self.assertEqual([catalog[i]["param"]["em_hpmax"] for i in range(4, 21, 4)],
                         [2487, 2365, 2750, 2188, 2143])
        for no, model, name in ((732, 5004, "ふなっしー"), (733, 5005, "武者ふなっしー"),
                                (739, 788, "銅たぬき"), (740, 789, "銀たぬき"),
                                (741, 790, "金たぬき"), (742, 791, "黒たぬき")):
            result = admin_database.list_characters(self.path, f"No.{no}", 1)
            self.assertEqual(result["total"], 1)
            self.assertEqual(result["characters"][0]["id"], model)
            entry = catalog[model]
            self.assertEqual((entry["name"], entry["model_id"], entry["collection_no"],
                              entry["param"]["book_no"]), (name, model, no, no))
        self.assertEqual(catalog[5004]["star_level"], 4)
        warrior = catalog[5005]["param"]
        self.assertEqual([warrior[k] for k in ("rarity_id", "em_attribute", "cost", "em_maxlv")], [4, 4, 8, 40])
        self.assertEqual([warrior[k] for k in ("em_hpmini", "em_atmini", "em_remini", "em_hpmax",
                                               "em_atmax", "em_remax")], [274, 274, 74, 674, 574, 274])
        self.assertEqual(warrior["em_cnat"]["em_cnatname"], "梨汁ブッシャー:;:.,*;")
        self.assertEqual(warrior["em_spat"]["em_spatname"], "空烈陣")
        self.assertNotEqual(catalog[733]["name"], "武者ふなっしー")
        self.assertEqual(catalog[536], before[536])
        necky = catalog[580]["param"]
        self.assertEqual((necky["em_name"], necky["rarity_id"], necky["em_attribute"],
                          necky["em_spat"]["em_geo"]), ("晴嵐ネッキー", 4, 2, 13))
        self.assertEqual([necky[key] for key in ("em_hpmini", "em_atmini", "em_remini")], [500] * 3)
        for model, turns in ((23, 1), (40, 2), (456, 1)):
            skill = catalog[model]["param"]["em_cnat"]
            self.assertEqual((skill["em_cnattypeid"], skill["em_cnat_countup"]), (12, turns))
        self.assertEqual(catalog[40]["param"]["em_attribute"], 4)
        self.assertEqual(catalog[5023]["star_id"], 4)
        for field in ("em_hpmini", "em_atmini", "em_remini", "em_cnat", "rarity_id"):
            self.assertEqual(catalog[5007]["param"][field], before[5007]["param"][field])
        self.assertEqual(catalog[5007]["param"]["em_spat"], before[5007]["param"]["em_spat"])
        param = catalog[801]["param"]
        self.assertEqual((param["cost"], param["em_hpmini"], param["em_hpmax"]), (22, 1186, 2193))
        self.assertEqual(param["em_cnat"]["em_cnatname"], "背水の陣LV3")
        self.assertEqual(param["em_cnat"]["em_cnattypeid"], 23)
        self.assertEqual(catalog[803]["param"]["em_cnat"]["em_cnat_purple"], 0.15)
        self.assertEqual(catalog[805]["param"]["em_cnat"]["em_cnat_red"], 0.15)
        self.assertEqual(catalog[806]["param"]["em_cnat"]["em_cnat_red"], 0.90)
        self.assertEqual(catalog[806]["param"]["em_cnat"]["em_cnat_green"], 1)
        self.assertEqual(catalog[533]["param"]["em_cnat"]["em_cnat_leaderat"], 0.25)
        self.assertEqual(restore_characters.restore(self.path, rates_only=True), [])
        self.assertEqual(param["em_spat"]["em_geo"], 13)
        self.assertEqual(param["em_spat"]["em_spatinst"], "全体攻撃を行い\n威力が４００％になる")
        detail = admin_database.character_detail(self.path, 801)
        admin_database.update_character_statistics(self.path, 801, {"cost": "17"}, detail["statistics_revision"])
        updated = character_definitions.load(self.path)[801]
        self.assertEqual(updated["param"]["cost"], 17)
        self.assertEqual(updated["awake_param"], catalog[801]["awake_param"])

    def test_statistics_edit_conflict_ranges_and_other_fields(self):
        detail = admin_database.character_detail(self.path, 1)
        original = character_definitions.load(self.path)
        catalog, result = admin_database.update_character_statistics(
            self.path, 1, {"em_hpmini": str(2 ** 32), "em_hpmax": str(2 ** 32 + 1), "em_atmax": "321"},
            detail["statistics_revision"])
        self.assertEqual(catalog[1]["param"]["em_hpmini"], 2 ** 32)
        self.assertEqual(catalog[1]["param"]["em_hpnow"], 2 ** 32)
        with self.assertRaisesRegex(ValueError, "初始值"):
            admin_database.update_character_statistics(
                self.path, 1, {"em_hpmax": "100"}, result["revision"])
        self.assertEqual(result["values"]["em_atmax"], "321")
        self.assertEqual(catalog[2], original[2])
        self.assertEqual(character_definitions.load(self.path)[1], catalog[1])
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.update_character_statistics(
                self.path, 1, {"em_hpmax": "123"}, detail["statistics_revision"])
        for value in ("9223372036854775808", "1.5", "--1", "9" * 100):
            with self.subTest(value=value), self.assertRaises(ValueError):
                admin_database.update_character_statistics(
                    self.path, 1, {"em_hpmini": value}, result["revision"])
        with self.assertRaises(ValueError):
            admin_database.update_character_statistics(
                self.path, 1, {"em_atmax": "2147483648"}, result["revision"])
        self.assertEqual(character_definitions.load(self.path)[1], catalog[1])

    def test_level_cap_is_validated_and_restored_for_owned_instances(self):
        detail = admin_database.character_detail(self.path, 1)
        old = int(detail["statistics"]["em_maxlv"])
        maximum = 10 if old != 10 else 11
        with self.assertRaisesRegex(ValueError, "between"):
            admin_database.update_character_statistics(
                self.path, 1, {"em_maxlv": "0"}, detail["statistics_revision"])
        catalog, updated = admin_database.update_character_statistics(
            self.path, 1, {"em_maxlv": str(maximum)}, detail["statistics_revision"])
        self.assertEqual(catalog[1]["param"]["em_maxlv"], maximum)
        player_fixtures.create_save(self.path, "player", 1)
        inventory_fixtures.initialize_starter_inventory(
            self.path, "player", character_definitions.stock_character(catalog, 1, db=seed_db()))
        admin_database.update_character_statistics(
            self.path, 1, {"em_maxlv": str(maximum + 1)}, updated["revision"])
        self.assertEqual(character_definitions.load(self.path)[1]["param"]["em_maxlv"], maximum + 1)
        from tools import restore_characters
        self.assertIn(1, restore_characters.restore(self.path, commit=True))
        self.assertEqual(character_definitions.load(self.path)[1]["param"]["em_maxlv"], 20)

    def test_initial_awakening_values_change_only_new_instances(self):
        catalog = character_definitions.load(self.path)
        player_fixtures.create_save(self.path, "player", 1)
        inventory_fixtures.initialize_starter_inventory(
            self.path, "player", character_definitions.stock_character(catalog, 1, db=seed_db()))
        raw = character_inventory.stock(self.path, "player")
        stock, = character_inventory.stock(self.path, "player", catalog)
        self.assertEqual(stock["awake_param"]["cost"], 100)
        before = catalog[1]["awake_param"].copy()
        detail = admin_database.character_detail(self.path, 1)
        maximum = character_synthesis.load_rules(self.path)["awakening_max_level"]
        catalog, result = admin_database.update_character_initial_values(
            self.path, 1, {"hp_up": "123", "atk_up": "234", "rec_up": "345",
                           "cost": "12", "lv": str(maximum)}, detail["initial_revision"])
        self.assertEqual(character_inventory.stock(self.path, "player"), raw)
        expected = {**stock, "awake_param": {**stock["awake_param"], "cost": 12}}
        self.assertEqual(character_inventory.stock(self.path, "player", catalog), [expected])
        new = character_definitions.stock_character(catalog, 1, 123, db=self.path)
        self.assertEqual(new["awake_param"], {**before, "hp_up": 123, "atk_up": 234, "rec_up": 345,
                                               "cost": 12, "lv": maximum, "lv_max": True})
        self.assertEqual(character_definitions.load(self.path), catalog)
        for changes in ({"lv": str(maximum + 1)}, {"hp_up": "-1"}, {"cost": "2147483648"},
                        {"lv": True}, {"sp_up": "1"}, {"awake_model_id": "1"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                admin_database.update_character_initial_values(self.path, 1, changes, result["revision"])
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.update_character_initial_values(self.path, 1, {"cost": "2"}, detail["initial_revision"])
        self.assertEqual(character_definitions.load(self.path), catalog)

    def test_model_edit_requires_existing_model_and_protects_history_and_story(self):
        catalog = character_definitions.load(self.path)
        detail = admin_database.character_detail(self.path, 1)
        with self.assertRaisesRegex(ValueError, "existing character"):
            admin_database.update_character_initial_values(
                self.path, 1, {"model_id": "2147483647"}, detail["initial_revision"])
        player_fixtures.create_save(self.path, "player", 1)
        with self.assertRaisesRegex(ValueError, "player data"):
            admin_database.update_character_initial_values(
                self.path, 1, {"model_id": str(catalog[2]["model_id"])}, detail["initial_revision"])
        player_fixtures.delete_save(self.path, "player")
        story = next(row for row in definition_database.read_story_characters(self.path)
                     if sum(character["model_id"] == row["model_id"] for character in catalog.values()) == 1)
        character = next(row for row in catalog.values() if row["model_id"] == story["model_id"])
        other_model = next(row["model_id"] for row in catalog.values() if row["model_id"] != story["model_id"])
        story_detail = admin_database.character_detail(self.path, character["id"])
        with self.assertRaisesRegex(ValueError, "story"):
            admin_database.update_character_initial_values(
                self.path, character["id"], {"model_id": str(other_model)}, story_detail["initial_revision"])
        target = next(row for row in catalog.values() if row["model_id"] != story["model_id"]
                      and row["id"] != character["id"])
        target_detail = admin_database.character_detail(self.path, target["id"])
        changed, result = admin_database.update_character_initial_values(
            self.path, target["id"], {"model_id": str(story["model_id"])}, target_detail["initial_revision"])
        self.assertEqual(changed[target["id"]]["model_id"], story["model_id"])
        self.assertEqual(changed[target["id"]]["param"]["model_id"], story["model_id"])
        self.assertEqual(character_definitions.load(self.path), changed)
        self.assertEqual(admin_database.character_detail(self.path, target["id"])["initial_revision"], result["revision"])

    def test_growth_rates_preserve_other_fields_and_check_ranges(self):
        detail = admin_database.character_detail(self.path, 1)
        before = character_definitions.load(self.path)
        catalog, result = admin_database.update_character_statistics(
            self.path, 1, {"em_hprate": "-1.25e2", "em_defrate": "1e308"}, detail["statistics_revision"])
        self.assertEqual(catalog[1]["param"]["em_hprate"], -125.0)
        self.assertEqual(character_definitions.load(self.path)[1], catalog[1])
        self.assertEqual(catalog[2], before[2])
        for invalid in ("1e309", "1.1e308", "1e-999", "NaN", "true", "1 2", "9" * 65):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                admin_database.update_character_statistics(
                    self.path, 1, {"em_hprate": invalid}, result["revision"])
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.update_character_statistics(
                self.path, 1, {"em_atrate": "1"}, detail["statistics_revision"])
        self.assertEqual(character_definitions.load(self.path)[1], catalog[1])

    def test_effect_edit_preserves_other_values_and_independent_copies(self):
        library = admin_database.skill_library(self.path)
        effect = next(item for item in library["effects"] if item["kind"] == "skill" and item["references"])
        source = next(item for item in library["records"] if item["id"] in effect["references"])
        fixtures.copy_skill(self.path, 99998, "skill", source["id"], source["revision"])
        before = definition_fixtures.read(self.path)[0]
        self.assertNotEqual(next(r["effect_id"] for r in before[2] if r["id"] == 99998), effect["id"])
        catalog, result = admin_database.update_skill_effect(
            self.path, effect["id"], "skill", {"em_cnat_red": "-1.25e2", "em_cnat_pink": "-2147483648"},
            effect["revision"])
        self.assertEqual(result["values"]["em_cnat_red"], "-125.0")
        after = definition_fixtures.read(self.path)[0]
        old_effect = next(item for item in before[3] if item["id"] == effect["id"])
        new_effect = next(item for item in after[3] if item["id"] == effect["id"])
        self.assertEqual(new_effect["param"], {**old_effect["param"], "em_cnat_red": -125.0,
                                                "em_cnat_pink": -(2 ** 31)})
        self.assertEqual(before[2], after[2])
        self.assertEqual(next(e for e in after[3] if e["id"] == 99998)["param"], old_effect["param"])
        self.assertEqual(character_definitions.load(self.path), catalog)
        self.assertEqual(set(result["skill_revisions"]),
                         {str(row["id"]) for row in before[2] if row["effect_id"] == effect["id"]})
        with self.assertRaisesRegex(ValueError, "changed"):
            admin_database.update_skill_effect(self.path, effect["id"], "skill",
                                               {"em_cnat_blue": "1"}, effect["revision"])
        for changes in ({"em_cnat_pink": "2147483648"}, {"em_cnat_red": "1e309"},
                        {"em_cnat_red": "1e-999"}, {"em_cnat_red": True}, {"unknown": "1"},
                        {"em_cnattypeid": "128"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                admin_database.update_skill_effect(self.path, effect["id"], "skill", changes, result["revision"])
        self.assertEqual(definition_fixtures.read(self.path)[0], after)
        special = next(item for item in library["effects"] if item["kind"] == "special")
        _, updated = admin_database.update_skill_effect(
            self.path, special["id"], "special", {"em_spattribute": "-2147483648"}, special["revision"])
        self.assertEqual(updated["values"]["em_spattribute"], "-2147483648")
        self.assertEqual(next(row for row in admin_database.skill_library(self.path)["effects"]
                              if row["id"] == special["id"])["revision"], updated["revision"])

    def test_missing_star_is_not_filled_in_by_the_catalog_or_editor(self):
        star_id = admin_database.character_detail(self.path, 1)["star_id"]
        with connect(self.path) as db, db:
            db.remove(tables.Stars, star_id=star_id)
        self.assertNotIn(star_id, [row["star_id"] for row in admin_database.stars(self.path)])
        with self.assertRaises(LookupError):
            admin_database.star_definition(self.path, star_id)
        with self.assertRaises(ValueError):
            character_definitions.load(self.path)

    def test_fixed_star_choices_round_trip_without_changing_the_star_table(self):
        def stored():
            with database.core.connect(self.path) as db:
                return db.execute("SELECT * FROM stars ORDER BY star_id").fetchall()

        before = stored()
        choices = admin_database.character_detail(self.path, 1)["stars"]
        self.assertEqual(choices, [{"star_id": key, "star_level": level}
                                   for level, key in enumerate((0, 2, 3, 4, 5, 6, 7), 1)])
        for key in (2, 3, 7, 0):
            detail = admin_database.character_detail(self.path, 1)
            admin_database.update_characters(self.path, [
                {"id": 1, "star_id": key, "expected": detail["revision"]}])
            row = character_definitions.load(self.path)[1]
            self.assertEqual(row["param"]["rarity_id"], key)
            self.assertEqual(row["star_level"], key or 1)
            listed = admin_database.list_characters(self.path, "1", 1)["characters"]
            self.assertEqual(next(c for c in listed if c["id"] == 1)["star_level"], key or 1)
        for key in (1, 8, -1, True):
            with self.assertRaises(ValueError):
                admin_database.update_characters(self.path, [
                    {"id": 1, "star_id": key, "expected": admin_database.character_detail(self.path, 1)["revision"]}])
        self.assertEqual(stored(), before)

    def test_invalid_batch_rolls_back_every_character(self):
        before = character_definitions.load(self.path)
        for change in (
                [{"id": 1, "name": "Changed"}, {"id": 2, "attribute": 5}],
                [{"id": 1, "skill_1": 1}],
                [{"id": 1, "skill_1": 2}],
                [{"id": 1, "name": ""}],
                [{"id": 1, "attribute": True}],
                [{"id": 1, "special_id": 1}],
                [{"id": 1, "name": "A"}, {"id": 1, "name": "B"}]):
            with self.subTest(change=change), self.assertRaises(ValueError):
                admin_database.update_characters(self.path, change)
            self.assertEqual(character_definitions.load(self.path), before)

    def test_skill_editor_cannot_remove_text_required_by_character_status(self):
        skill = next(row for row in admin_database.skill_library(self.path)["records"]
                     if row["kind"] == "special" and 1 <= row["param"]["em_geo"] <= 20)
        with self.assertRaisesRegex(ValueError, "invalid skill text"):
            admin_database.update_skill_text(self.path, skill["id"], "special", skill["name"], "",
                {"name": skill["name"], "description": skill["description"]})
        unchanged = next(row for row in admin_database.skill_library(self.path)["records"]
                         if row["kind"] == "special" and row["id"] == skill["id"])
        self.assertEqual(unchanged, skill)

    def test_skill_fixture_preserves_parameters_and_checks_versions(self):
        library = admin_database.skill_library(self.path)["records"]
        source = next(row for row in library if row["kind"] == "skill"
                      and row["param"]["em_cnattypeid"] in (56, 57))
        with self.assertRaisesRegex(ValueError, "changed"):
            fixtures.copy_skill(self.path, 99998, "skill", source["id"], "stale")
        fixtures.copy_skill(self.path, 99998, "skill", source["id"], source["revision"])
        special = next(row for row in library if row["kind"] == "special" and 1 <= row["param"]["em_geo"] <= 20)
        fixtures.copy_skill(self.path, 99997, "special", special["id"], special["revision"])
        with connect(self.path) as db, db:
            db.execute("INSERT INTO special_effects VALUES (1, 100, 0, 0, 0)")
            db.execute("INSERT INTO specials VALUES (1, 'Legacy special', 'Unused legacy placeholder.', 1)")
        library = admin_database.skill_library(self.path)["records"]
        unverified = next(row for row in library if row["kind"] == "special" and row["param"]["em_geo"] == 100)
        with self.assertRaisesRegex(ValueError, "unverified"):
            fixtures.copy_skill(self.path, 99996, "special", unverified["id"], unverified["revision"])
        copied = next(row for row in admin_database.skill_library(self.path)["records"] if row["id"] == 99998)
        self.assertEqual(copied["param"], source["param"])

    def test_skill_text_updates_copy_revision(self):
        source = next(row for row in admin_database.skill_library(self.path)["records"]
                      if row["kind"] == "skill" and row["param"]["em_cnattypeid"] in (56, 57))
        _, revision = admin_database.update_skill_text(
            self.path, source["id"], source["kind"], "New name", source["description"],
            {"name": source["name"], "description": source["description"]})
        with self.assertRaisesRegex(ValueError, "changed"):
            fixtures.copy_skill(self.path, 99998, "skill", source["id"], source["revision"])
        fixtures.copy_skill(self.path, 99998, "skill", source["id"], revision)

    def test_all_special_types_and_four_slots_survive_reinitialization(self):
        before = character_definitions.load(self.path)
        changes = [{"id": number, "special": {"em_geo": number},
                    "skill_1": 2001, "skill_2": 2000,
                    "skill_3": 2000, "skill_4": 2001} for number in range(1, 21)]
        changes[0]["special"].update({"em_spattribute": 4, "em_spaticonid": 8, "em_spateffectid": 12})
        catalog, _ = admin_database.update_characters(self.path, changes)
        self.path.mysql.verify()
        reloaded = character_definitions.load(self.path)
        for number in range(1, 21):
            param = reloaded[number]["param"]
            self.assertEqual(param["em_spat"]["em_geo"], number)
            self.assertEqual(param["em_cnat"]["em_cnattypeid"], 57)
            self.assertEqual(param["em_cnat2"]["em_cnattypeid"], 56)
            self.assertEqual(param["em_cnat3"]["em_cnattypeid"], 56)
            self.assertEqual(param["em_cnat4"]["em_cnattypeid"], 57)
            if number != 1:
                for field in ("em_spattribute", "em_spaticonid", "em_spateffectid"):
                    self.assertEqual(param["em_spat"][field], before[number]["param"]["em_spat"][field])
        self.assertEqual(reloaded[1]["param"]["em_spat"]["em_spattribute"], 4)
        self.assertEqual(reloaded[1]["param"]["em_spat"]["em_spaticonid"], 8)
        self.assertEqual(reloaded[1]["param"]["em_spat"]["em_spateffectid"], 12)
        self.assertEqual(reloaded[21], before[21])
        self.assertEqual(catalog[1], reloaded[1])
        with self.assertRaises(ValueError):
            admin_database.update_characters(self.path, [
                {"id": 1, "special": {"em_geo": 2}}, {"id": 2, "special": {"em_geo": 21}}])
        self.assertEqual(character_definitions.load(self.path)[1], reloaded[1])

    def test_collection_fields_preserve_identity_inventory_and_formation(self):
        player_fixtures.create_save(self.path, "player", 1)
        before = character_definitions.load(self.path)
        inventory_fixtures.initialize_starter_inventory(
            self.path, "player", character_definitions.stock_character(before, 1, db=seed_db()))
        stock = character_inventory.stock(self.path, "player", before)
        formation = character_inventory.equip_data(self.path, "player", before)
        before_param = before[1]["param"]
        detail = admin_database.character_detail(self.path, 1)
        self.assertEqual(detail["revision"], admin_database.list_characters(self.path, "1", 1)["characters"][0]["revision"])
        changed, _ = admin_database.update_characters(self.path, [
            {"id": 1, "expected": detail["revision"], "collection_no": 90000},
        ])
        self.assertEqual(changed[1]["collection_no"], 90000)
        self.assertEqual(changed[1]["param"], dict(before_param, book_no=90000))
        entries = inventory_fixtures.from_stock(stock, changed)
        self.assertEqual([row["param"]["em_id"] for row in entries], [1])
        stock[0]["param"]["book_no"] = 90000
        formation["equipData"]["tbl_list"][0]["charaList"][0]["param"]["book_no"] = 90000
        self.assertEqual(character_inventory.stock(self.path, "player", changed), stock)
        self.assertEqual(character_inventory.equip_data(self.path, "player", changed), formation)
        with self.assertRaisesRegex(ValueError, "duplicate collection number"):
            admin_database.update_characters(self.path, [
                {"id": 1, "name": "rolled back"}, {"id": 2, "collection_no": 90000}])
        self.path.mysql.verify()
        reloaded = character_definitions.load(self.path)
        self.assertEqual(reloaded[1], changed[1])
        self.assertNotIn("costume_change_id", reloaded[1])
        self.assertEqual(reloaded[1]["id"], 1)
        self.assertEqual(reloaded[1]["model_id"], before[1]["model_id"])
        self.assertEqual((entries[0]["collection_no"], entries[0]["got_flag"]), (90000, True))

    def test_collection_numbers_can_be_swapped_atomically(self):
        first = admin_database.character_detail(self.path, 1)
        second = admin_database.character_detail(self.path, 2)
        catalog, _ = admin_database.update_characters(self.path, [
            {"id": 1, "expected": first["revision"], "collection_no": second["collection_no"]},
            {"id": 2, "expected": second["revision"], "collection_no": first["collection_no"]}])
        self.assertEqual(catalog[1]["collection_no"], second["collection_no"])
        self.assertEqual(catalog[2]["collection_no"], first["collection_no"])


if __name__ == "__main__":
    unittest.main()
