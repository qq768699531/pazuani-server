import tempfile
import unittest
from pathlib import Path

from database.core import connect
from tests.mysql_instance import seed_db, test_db
from game.character_sources import research_data
from tools import audit_characters as audit


class IncrementalAuditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "index.json"
        self.items = [dict(id=i, number=n, model=m, name=name, state="公开", defects=[])
                      for i, n, m, name in [(1, 4607, 7245, "弓"), (2, 4697, 7340, "宝箱"), (3, 700, 55, "宝箱＋")]]
        self.sources = [
            ("探索表", 4697, None, {"name": "宝箱", "nameOptions": ["宝箱", "別名"]}, ["quest"]),
            ("闪光配对", None, 55, {"name": "宝箱＋", "pair": {"source": 7340, "name": "宝箱"}}, ["pair"]),
            ("报道未编号", None, 7245, {"name": "弓"}, ["story"]),
        ]

    def refresh(self):
        cache = audit.AuditCache(self.path, self.root)
        result = audit.audit(self.items, self.sources, cache=cache)
        self.assertEqual(result, audit.audit(self.items, self.sources))
        return cache, cache.save()

    def test_reuse_and_invalidation_follow_the_reference_and_source(self):
        image = self.root / "No_7340.assetbundle"
        image.write_bytes(b"portrait")
        cache, counts = self.refresh()
        self.assertEqual(counts["核对"], 6)
        self.assertEqual(cache.find("name", "別名")[0]["current"], 4697)
        self.assertEqual(cache.find("number", "4607")[0]["name"], "弓")
        self.assertEqual(len(cache.find("model", "7340")), 3)
        stamp = self.path.stat().st_mtime_ns
        self.assertEqual(self.refresh()[1]["核对"], 0)
        self.assertEqual(self.path.stat().st_mtime_ns, stamp)
        image.write_bytes(b"new portrait")
        self.assertEqual(self.refresh()[1]["涉及图鉴号"], [700, 4697])
        self.items[1]["name"] = "別名"
        cache, counts = self.refresh()
        self.assertEqual(counts["复用"], 3)
        self.assertIn("配对来源已变", cache.find("number", "700")[0]["issues"])
        self.sources[0][-1][0] = "new link"
        self.assertEqual(self.refresh()[1]["核对"], 1)
        self.sources.pop(0)
        cache, counts = self.refresh()
        self.assertEqual(counts["涉及图鉴号"], [4697])
        self.assertFalse(any(r.get("kind") == "探索表" for r in cache.find("model", "7340")))

    def test_renumbering_conflicts_and_same_name_lists_are_updated(self):
        self.refresh()
        self.sources.append(("攻略表", 4697, None, {"name": "另一名"}, ["guide"]))
        cache, _ = self.refresh()
        self.assertIn("同号异名", cache.find("number", "4697")[0]["issues"])
        self.sources[0] = ("探索表", 4607, None, {"name": "宝箱"}, ["quest"])
        self.items[0]["name"] = "宝箱"
        cache, _ = self.refresh()
        self.assertEqual(cache.find("number", "4607")[0]["sameName"], "4607 / 4697")
        self.assertNotIn("同号异名", cache.find("number", "4697")[0]["issues"])

    def test_fast_lookup_rejects_changed_inputs_and_damaged_cache(self):
        db = self.items
        cache = audit.AuditCache(self.path, self.root)
        self.assertFalse(cache.unchanged(db))
        audit.audit(self.items, self.sources, cache=cache)
        cache.save()
        warm = audit.AuditCache(self.path, self.root)
        self.assertTrue(warm.unchanged(db))
        self.assertEqual(warm.find("number", "4697"), cache.find("number", "4697"))
        self.assertFalse(audit.AuditCache(self.path, self.root).unchanged(db + [{"id": 12}]))
        self.path.write_bytes(b'{"truncated":')
        self.assertEqual(self.refresh()[1]["复用"], 0)


class CharacterAuditTests(unittest.TestCase):
    def test_reports_printed_number_even_if_model_or_name_matches_another_row(self):
        rows = [
            dict(number=486, id=530, model=530, state="公开", name="飯富", defects=[]),
            dict(number=530, id=574, model=574, state="公开", name="Character 574", defects=[]),
        ]
        sources = [("报道编号", 530, 530, {"name": "飯富"}, [])]
        catalog, checks = audit.audit(rows, sources)
        self.assertFalse(catalog[0]["numbered"])
        self.assertEqual(checks[0]["current"], 530)
        self.assertEqual(checks[0]["sameName"], "486")
        self.assertIn("名称占位", checks[0]["issues"])
        _, missing = audit.audit(rows[:1], sources)
        self.assertIn("无对应项", missing[0]["issues"])

    def test_accepted_wiki_name_still_checks_the_cards_stats(self):
        row = dict(id=116, number=116, model=116, state="公开", name="無幻果心居士", cost=9, defects=[])
        source = dict(name="幻聖果心居士", nameOptions=["無幻果心居士", "幻聖果心居士"], cost=11)
        catalog, checks = audit.audit([row], [("FC2 图鉴", 116, 116, source, [])])
        self.assertNotIn("name", catalog[0]["gaps"].split())
        self.assertEqual(checks[0]["issues"], "cost=9→11")

    def test_reports_conflicts_and_only_compares_same_character(self):
        row = dict(id=7, number=4626, model=99, state="公开", name="甲", cost=24, defects=[])
        sources = [("探索表", 4626, None, {"name": "甲", "cost": 22}, []),
                   ("攻略表", 4626, None, {"name": "乙", "cost": 21}, [])]
        _, checks = audit.audit([row], sources)
        self.assertTrue(all("同号异名" in r["issues"] for r in checks))
        self.assertIn("cost=24→22", checks[0]["issues"])
        self.assertNotIn("cost", checks[1]["issues"])

    def test_awakening_and_intermediate_stats_are_not_initial_or_max_values(self):
        cards = research_data.screens
        for number, row in cards.items():
            self.assertNotIn("model", row)
            self.assertIn("truth.bahamut.com.tw/", row["image"])
            self.assertTrue(number.isdecimal())
            if "observation" in row:
                self.assertTrue(1 < row["observation"]["level"] < row["maxLevel"])
                self.assertFalse({"hp", "attack", "recovery", "maxHp", "maxAttack", "maxRecovery"} & row.keys())
        self.assertEqual((cards["2681"]["hp"], cards["2681"]["maxHp"]), (1975, 3397))
        self.assertNotEqual(cards["2681"]["image"], cards["2681"]["maxImage"])
        self.assertEqual(audit.reported({"skills": ["甲", "乙 LV1 [+0]", "丙 LV2"]}),
                         {"skill_1": "甲", "skill_2": "乙LV1", "unlock_1": 0, "skill_3": "丙LV2"})

    def test_reviewed_images_agree_with_current_fc2_numbers_in_both_directions(self):
        evidence = list(research_data.evidence())
        images = {}
        models = {}
        screens = research_data.screens
        for kind, number, model, row, _ in evidence:
            if kind == "FC2 图鉴" and row.get("screenNo"):
                self.assertEqual(number, row["screenNo"])
                self.assertIsNotNone(model)
                self.assertIn(screens[str(number)]["name"], row.get("nameOptions", [row["name"]]))
            elif kind == "海报" and row.get("detailImage") and row.get("number"):
                self.assertEqual(number, row["number"])
            elif kind not in {"图鉴截图", "详情截图", "图鉴头像"} or model is None:
                continue
            self.assertEqual(images.setdefault(number, model), model, (kind, number))
            self.assertEqual(models.setdefault(model, number), number, (kind, model))

        # Some cards have a readable No. but no independent artwork comparison.
        self.assertNotIn(334, images)
        self.assertEqual(screens["334"]["name"], "石田三成＋")
        self.assertEqual([images[no] for no in range(4013, 4017)], [4707, 4708, 4709, 4710])
        self.assertEqual(images[4199], 4680)
        self.assertEqual(images[4201], 4678)
        self.assertEqual(images[824], 5023)
        self.assertNotIn(828, images)
        for kind, number, model, row, _ in evidence:
            if kind == "FC2 旧号":
                self.assertIsNone(number)
                self.assertNotEqual(images[row["wikiNumber"]], model)
                self.assertNotIn(model, models)
                continue
            if kind != "FC2 图鉴" or row.get("ambiguous"):
                continue
            if number in images:
                self.assertEqual(model, images[number], number)
            if model in models:
                self.assertEqual(number, models[model], model)
            if str(number) in screens:
                self.assertIn(screens[str(number)]["name"], row.get("nameOptions", [row["name"]]), number)
            if row.get("wikiNumber"):
                self.assertIn(number, images)

    def test_no_filenames_or_compatibility_numbers_in_numbered_sources(self):
        rows = list(research_data.evidence())
        self.assertEqual({model: no for kind, no, model, _, _ in rows if kind == "图鉴截图"},
                         {180: 160, 1045: 1097, 1207: 921, 1616: 1395, 3489: 2999, 3531: 3042})
        self.assertEqual({model: no for kind, no, model, _, _ in rows if kind == "进化宣传图"},
                         {4607: None, 7092: None})
        editions = [(no, row["stars"], links[0].split("/")[-1]) for kind, no, model, row, links in rows
                    if kind in ("海报", "海报异版") and model == 5097]
        self.assertEqual(editions, [(None, 5, "UTAU_main2.jpg"), (None, 4, "gacha_sengoku_UTAU_Sugoroku_main.jpg")])
        printed = {model: no for kind, no, model, _, _ in rows if kind == "报道编号"}
        self.assertEqual([printed[k] for k in (1, 20, 164, 530, 580, 5004, 5005)], [1, 20, 144, 530, 536, 732, 733])
        self.assertTrue({373, 557, 789, 790, 805}.isdisjoint(printed))
        numbers = [n for kind, n, _, _, _ in rows if kind == "报道编号"]
        self.assertEqual(len(set(numbers)), len(numbers))
        self.assertEqual(sum(kind == "报道编号" and r["source"] == "20130219_131331"
                             for kind, _, _, r, _ in rows), 15)

    def test_seed_artwork_roles_follow_evidence(self):
        items = {r["model"]: r for r in audit.catalog(seed_db())}
        self.assertEqual(items[305265]["state"], "觉醒")
        self.assertEqual(items[309304]["state"], "换装")
        self.assertEqual(items[300530]["state"], "用途待核")
        self.assertEqual(items[5103]["state"], "觉醒")

    def test_audit_distinguishes_awake_costume_and_unassigned_art(self):
        with tempfile.TemporaryDirectory() as folder:
            path = test_db(folder)
            with connect(path) as db, db:
                db.execute("UPDATE character_models SET awake_model_id=300530, costume_model_id=300553 WHERE id=1")
            items = {r["model"]: r for r in audit.catalog(path)}
            self.assertEqual(items[300530]["state"], "觉醒")
            self.assertEqual(items[300553]["state"], "换装")

    def test_read_only_audit_uses_character_identity_and_reports_missing_parameters(self):
        with tempfile.TemporaryDirectory() as folder:
            path = test_db(folder)
            with connect(path) as db, db:
                db.execute("UPDATE characters SET collection_visible=0 WHERE id=3")
                db.execute("UPDATE character_parameters SET em_hpmini=em_hpmax+1 WHERE id=1")
                db.execute("DELETE FROM character_parameters WHERE id=2")
            items = list(audit.catalog(path))
            overview, _ = audit.audit(items, [], {2, 3})
            self.assertEqual(items, list(audit.catalog(path)))
            by_id = {r["id"]: r for r in overview}
            self.assertEqual(len(by_id), len(list(audit.catalog(seed_db()))))
            self.assertEqual(by_id[1]["no"], 1)
            self.assertIn("maxHp<hp", by_id[1]["issues"])
            self.assertIn("缺立绘文件", by_id[1]["issues"])
            self.assertIn("缺参数行", by_id[2]["issues"])
            self.assertEqual(by_id[3]["state"], "公开")
            self.assertTrue(all(row["state"] != "公开" for row in overview if row["model"] >= 300000))
