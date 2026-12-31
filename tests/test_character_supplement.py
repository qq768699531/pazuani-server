import tempfile
import unittest

from tests.mysql_instance import test_db
from tools.character_data.character_sources import research_data
from game import character_definitions
from database import core
from tools import restore_characters
from tools import character_posts, complete_characters as groups, restore_posters


class GroupTests(unittest.TestCase):
    def test_both_rows_and_no_theme(self):
        row = dict(author="racjin_pazani", text="武将をご紹介！左から「甲」「乙」下の段の左から「丙」「丁」テーマは「合戦」")
        self.assertEqual([e["name"] for e in character_posts.introductions(row)], list("甲乙丙丁"))

    def test_supplement(self):
        data = research_data.supplement
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = temporary.name
        paths = test_db(folder)
        # 没有原图数值的字段应保留导入前的成长配置。
        with core.connect(paths) as db:
            prior = {m: stats for m, *stats in db.execute(
                "SELECT model_id,em_hpmax,em_atmax,em_remax,em_remini FROM character_parameters "
                "JOIN character_models USING(id) WHERE model_id IN (3434,3435,4793)")}
        restore_characters.restore(paths, commit=True)
        restore_characters.restore(paths, artwork=True, commit=True)
        restore_posters.restore(paths, True)
        with core.connect(paths) as db:
            numbers = dict(db.execute("SELECT id,collection_no FROM characters"))
            db.execute("UPDATE character_parameters SET cost=45 WHERE id=5392")
            db.commit()
        preview = groups.restore(paths)
        self.assertIn(5392, preview)
        self.assertEqual(groups.restore(paths, True), preview)
        self.assertEqual(groups.restore(paths), [])
        # The current seed already supplies the commemorative names. Confirm
        # they survived import, then exercise the earlier blank-name stage.
        with core.connect(paths) as db, db:
            for model, color in zip((123, 127, 131, 135, 139), "紅蒼碧金紫"):
                name, = db.execute("SELECT name FROM characters JOIN character_models USING(id) "
                                   "WHERE model_id=%s", (model,)).fetchone()
                self.assertEqual(name, color + "の歌舞伎題目")
                db.execute("UPDATE characters JOIN character_models USING(id) SET name=%s WHERE model_id=%s",
                           (f"Character {model}", model))
        self.assertEqual(set(groups.restore(paths, True)), {123, 127, 131, 135, 139})
        with core.connect(paths) as db:
            reviewed = research_data.panels
            owners = {number: key for key, number in numbers.items()}
            for model, row in reviewed.items():
                if "number" in row:
                    key = int(model)
                    self.assertIn("detailImage", row)
                    numbers[owners[row["number"]]], numbers[key] = numbers[key], row["number"]
            self.assertEqual(dict(db.execute("SELECT id,collection_no FROM characters")), numbers)
            catalog = {m: (no, name, star, cost) for m, no, name, star, cost in db.execute(
                """SELECT m.model_id,collection_no,name,c.star_id,cost FROM characters c
                JOIN character_parameters p USING(id) JOIN character_models m USING(id)""")}
            self.assertEqual(len(catalog), len(numbers))
            for number, model in {**data["quests"], **data["guides"]}.items():
                self.assertEqual(catalog[model][0], int(number))
            self.assertEqual(catalog[7161][1], "識者・シャクシャイン")
            gameplay = {c["model_id"]: c["param"] for c in character_definitions.load(paths).values()}
            self.assertEqual(gameplay[7106]["awake_skill_3"], 99)
            self.assertEqual(catalog[5392][3], 45)  # No reported cost.
            def panel(model):
                return tuple(db.execute("""SELECT c.star_id,p.em_hpmax,p.em_atmax,p.em_remax,
                    s.name,a.name,b.name FROM characters c JOIN character_parameters p ON c.id=p.id
                    JOIN character_models m ON c.id=m.id JOIN character_skills k ON c.id=k.id
                    JOIN specials s ON k.special_id=s.id JOIN skills a ON k.skill_1=a.id
                    JOIN skills b ON k.skill_2=b.id WHERE m.model_id=%s""", (model,)).fetchone())
            self.assertEqual(panel(3434)[1:4], tuple(prior[3434][:3]))
            self.assertEqual(panel(3435)[1:4], (2682, 3440, 136))
            self.assertEqual(db.execute("SELECT em_remini FROM character_parameters JOIN character_models USING(id) WHERE model_id=3435")
                             .fetchone()[0], prior[3435][3])
            self.assertEqual(panel(4793), (5, *prior[4793][:3], "極楽激", "神気血気・嵐LV2", "嵐の召喚"))
            self.assertEqual(panel(4794)[:5], (6, 1923, 2133, 1043, "極楽激"))
            self.assertNotIn("skills", reviewed["4794"])
            self.assertEqual(panel(5139)[5:], ("螺旋突き", "なみのり"))
            self.assertEqual(panel(5089)[0], 3)
            self.assertEqual([gameplay[5089][f"awake_skill_{i}"] for i in (1, 2, 3)], [40, 75, 99])
            self.assertEqual(panel(5160)[1:4], (3517, 3528, 255))
            self.assertEqual(panel(5161)[1:4], (4090, 4147, 302))
            self.assertEqual(panel(5380)[4], "空斬激")
            self.assertEqual(panel(5379)[4], "海斬激")
            self.assertEqual(panel(5279)[1:4], (2143, 2059, 267))
            self.assertEqual(panel(5280)[4], panel(5279)[4])
            self.assertEqual(panel(5285)[1:4], (2061, 2135, 253))
            self.assertEqual(panel(5138)[5:], ("獣王の覇気", "王者の闘気"))
            self.assertEqual(panel(5142)[5:], ("デグスタの戦技", "乱れ斬り"))
            self.assertEqual(panel(5323)[4:6], ("天突", "魔の休息LV3"))
            self.assertEqual(panel(5130)[5], "火の力LV1")
            self.assertEqual(panel(5181)[4:], ("なし", "", ""))
            self.assertEqual(gameplay[5181]["em_spat"]["em_geo"], 0)
            self.assertEqual(catalog[5273], (5155, "小松美羽・狛犬画", 4, 12))
            self.assertEqual([gameplay[5273][field] for field in
                              ("book_no", "em_hpmini", "em_hpnow", "em_atmini", "em_remini", "em_maxlv")],
                             [5155, 735, 735, 768, 256, 45])
            self.assertEqual([catalog[m][3] for m in (5174, 5216)], [20, 24])
            for model in (5240, 5251):
                self.assertNotEqual(catalog[model][0], 4475)
            skill_rows = dict(db.execute("SELECT id,description FROM skills"))
            for model, *slots in db.execute("SELECT model_id,skill_1,skill_2,skill_3,skill_4 FROM character_skills JOIN character_models USING(id)"):
                for i, label in enumerate(reviewed.get(str(model), {}).get("skills", [])):
                    self.assertTrue(skill_rows[slots[i]].strip(), (model, label))
            variants = research_data.variants
            self.assertGreaterEqual(len(variants), 192)
            self.assertEqual(catalog[445][1], "第六天魔王・織田信長＋")
            # 名称配对不推断星级，不覆盖 No.400 和 No.510 各自记载的 Cost。
            self.assertEqual(catalog[444][2:4], (0, 28))
            for target, item in variants.items():
                source_name = catalog[item["source"]][1]
                self.assertEqual(source_name, item["name"])
                name = source_name[:-1] if source_name.endswith(("＋", "+")) else source_name + "＋"
                self.assertEqual(catalog[int(target)][1], name)
            self.assertEqual(catalog[554][2:4], (0, 26))
            self.assertEqual(catalog[3996][1], "楠木正行")
            self.assertEqual(catalog[5026][1], "Character 5026")
            self.assertEqual(catalog[827][1], "帰蝶")
            reward = db.execute("""SELECT p.cost,p.em_hpmax,p.em_atmax,p.em_remax,s.name
                FROM characters c JOIN character_parameters p ON p.id=c.id
                JOIN character_skills k ON c.id=k.id JOIN specials s ON s.id=k.special_id WHERE c.collection_no=4625""").fetchone()
            self.assertEqual(tuple(reward), (24, 2781, 3002, 291, "地獄激"))
            for model, name, stars in (
                (632, "日向守・明智光秀", 6), (633, "反逆者・明智光秀", 7),
                (776, "駿河守護職・今川義元", 6), (777, "雅王・今川義元", 7),
                (1003, "知将・毛利元就", 6), (1004, "謀神・毛利元就", 7),
                (5041, "まるかげ", 4), (5084, "獣音ロウ", 4), (5086, "戯歌ラカン", 6),
                (5097, "獣音ロウ-TS2S", 5), (5129, "ピョン吉", 4), (5130, "武者ピョン吉", 4),
                (5137, "仁の剣虎ホエマル", 6), (5138, "生ける伝説ガンダロフ", 6),
                (5142, "王子シュバル", 4), (8777, "雷電震右エ門", 0),
                (5147, "王子ナダル", 6), (100111, "クロネコ", 0),
            ):
                self.assertEqual(catalog[model][1:3], (name, stars))
            self.assertEqual(catalog[5129][3], 8)
            self.assertEqual(panel(5129)[1:6], (1000, 900, 150, "星突", "火の力LV1"))
            self.assertEqual(gameplay[5384]["awake_skill_3"], 0)
            for model, row in data["models"].items():
                expected = reviewed.get(model, row)
                self.assertEqual(catalog[int(model)][1:3], (expected["name"], expected.get("stars", 0)))
                if "estimatedCost" in row:
                    self.assertEqual(catalog[int(model)][3], row["estimatedCost"])
