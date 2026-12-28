"""Native form registration against disposable game tables and Studio metadata."""
import json
import unittest

from database.mysql_store import Pool, TABLES
from tests.mysql_instance import instance
from tools.directus_characters import configure


class CharacterCollections(unittest.TestCase):
    def setUp(self):
        mysql = instance()
        schema = self._testMethodName
        with mysql.admin.cursor() as c:
            c.execute(f"CREATE DATABASE {schema}")
            for table in TABLES:
                c.execute(f"CREATE TABLE {schema}.`{table}` LIKE pazuani_test.`{table}`")
        self.pool = Pool(database=schema, **mysql.options)
        self.addCleanup(self.pool.close)
        with self.pool.lease() as db, db.cursor() as c:
            c.execute("CREATE TABLE directus_roles (id INT, name TEXT)")
            c.execute("CREATE TABLE directus_access (role INT, policy INT)")
            c.execute("CREATE TABLE directus_policies (id INT, name TEXT, app_access INT, admin_access INT)")
            c.execute("INSERT INTO directus_roles VALUES (1,'资料编辑'),(2,'游戏管理员'),(3,'其他')")
            c.execute("INSERT INTO directus_access SELECT id,id FROM directus_roles")
            c.execute("INSERT INTO directus_policies SELECT id,name,1,0 FROM directus_roles")
            c.execute("""CREATE TABLE directus_collections (collection VARCHAR(64) PRIMARY KEY, icon TEXT,
                hidden INT DEFAULT 0, `group` TEXT, collapse VARCHAR(32) DEFAULT 'open', display_template TEXT, translations JSON, accountability TEXT, sort INT)""")
            c.execute("""CREATE TABLE directus_fields (collection VARCHAR(64), field VARCHAR(64),
                special TEXT, interface TEXT, readonly INT, hidden INT, sort INT, width TEXT, translations JSON,
                required INT, note TEXT, options JSON, display TEXT, display_options JSON, UNIQUE(collection,field))""")
            c.execute("""INSERT INTO directus_fields(collection,field,readonly,interface) VALUES
                         ('skills','effect_id',1,'pazuani-item-identity'),
                         ('specials','effect_id',1,'pazuani-item-identity')""")
            c.execute("CREATE TABLE directus_relations (many_collection TEXT, many_field TEXT, one_collection TEXT)")
            c.execute("""CREATE TABLE directus_permissions (policy INT, collection VARCHAR(64),
                action VARCHAR(32), fields TEXT, permissions JSON, UNIQUE(policy,collection,action))""")
            c.execute("""CREATE TABLE directus_presets (id INT AUTO_INCREMENT PRIMARY KEY, collection TEXT,
                layout TEXT, layout_query JSON, layout_options JSON, filter JSON, bookmark TEXT, user TEXT, role TEXT)""")
            c.execute("INSERT INTO character_models VALUES (1,1,0,NULL),(17,5103,0,NULL)")
            db.commit()

    def assert_links(self, c):
        c.execute("""SELECT r.many_collection,r.many_field,r.one_collection,f.interface,f.readonly
                     FROM directus_relations r JOIN directus_fields f
                     ON f.collection=r.many_collection AND f.field=r.many_field
                     WHERE f.special='m2o' AND r.many_field!='identity'""")
        self.assertCountEqual(c.fetchall(), [
            ("characters","star_id","stars","select-dropdown-m2o",0),
            ("character_skills","special_id","specials","select-dropdown-m2o",1),
            ("skills","effect_id","skill_effects","pazuani-item-identity",1),
            ("specials","effect_id","special_effects","pazuani-item-identity",1),
            *(("character_skills", f"skill_{n}", "skills","select-dropdown-m2o",0) for n in range(1,5)),
        ])

    def test_new_character_forms(self):
        configure(self.pool, apply=True)
        with self.pool.lease() as db, db.cursor() as c:
            self.assert_links(c)
            c.execute("SELECT collection,translations FROM directus_collections WHERE hidden=0")
            collections = {k: json.loads(v)[0]["translation"] for k, v in c}
            self.assertEqual(collections, {"characters": "武将图鉴", "character_models": "武将模型",
                "character_parameters": "武将属性", "character_skills": "武将技能"})
            c.execute("SELECT policy,collection,action FROM directus_permissions")
            self.assertCountEqual(c.fetchall(), [(p, k, a) for p in (1, 2) for k in collections for a in ("read", "update")])
            c.execute("SELECT collection,field FROM directus_fields WHERE readonly=0")
            editable = set(c)
            self.assertEqual({f for k, f in editable if k == "character_models"},
                             {"model_id", "awake_model_id", "costume_model_id"})
            self.assertIn(("characters", "name"), editable)
            c.execute("""SELECT collection,field FROM directus_fields WHERE readonly=1 AND hidden=0
                         AND special='alias' AND field IN ('name','collection_no')""")
            self.assertCountEqual(c.fetchall(), [(table, field) for table in collections if table != "characters"
                                                 for field in ("name", "collection_no")])
            self.assertIn(("character_parameters", "attribute"), editable)
            self.assertNotIn(("character_parameters", "em_attribute"), editable)
            self.assertIn(("character_skills", "em_geo"), editable)
            self.assertNotIn(("character_skills", "special_id"), editable)
            c.execute("SELECT collection FROM directus_fields WHERE field='form_revision' AND hidden=1")
            self.assertCountEqual([k for k, in c], collections)
            c.execute("SELECT filter FROM directus_presets WHERE collection='character_parameters'")
            self.assertIn({"id": {"_nin": [17]}}, json.loads(c.fetchone()[0])["_and"])

    def test_merge_keeps_personal_views_and_removes_shared_gallery(self):
        with self.pool.lease() as db, db.cursor() as c:
            c.execute("CREATE TABLE ai_prompts (id INT PRIMARY KEY)")
            c.execute("ALTER TABLE character_models ADD COLUMN identity BIGINT GENERATED ALWAYS AS (id) VIRTUAL INVISIBLE")
            c.execute("INSERT INTO directus_collections(collection,hidden) VALUES ('characters',1),('character_models',0)")
            c.execute("INSERT INTO directus_collections(collection,sort) VALUES ('story_schedule',8),('stars',14)")
            c.execute("""INSERT INTO directus_fields(collection,field,special,sort) VALUES
                ('character_models','identity','m2o',NULL),('character_models','portrait','file',2),
                ('character_models','name','alias,no-data',7),('character_models','skill_1','alias,no-data',8)""")
            c.execute("INSERT INTO directus_relations VALUES ('character_models','identity','characters')")
            c.execute("""INSERT INTO directus_presets(collection,layout,user,bookmark) VALUES
                ('character_models','cards',NULL,NULL),('character_models','cards','editor',NULL),
                ('character_models','pazuani-models','editor','私人'),
                ('character_models','pazuani-models',NULL,'模型资源')""")
            c.execute("""INSERT INTO directus_permissions VALUES
                (1,'characters','read','*','{}'),(1,'character_models','read','*','{}'),
                (1,'character_models','update','*','{}'),(2,'characters','read','*','{}'),
                (2,'character_models','read','*','{}'),(2,'character_models','update','*','{}')""")
            c.execute("SELECT * FROM directus_presets ORDER BY id")
            before = c.fetchall()[:-1]
            db.commit()
        configure(self.pool)
        configure(self.pool, apply=True)
        with self.pool.lease() as db, db.cursor() as c:
            c.execute("""INSERT INTO directus_presets(collection,layout,user,layout_query) VALUES
                         ('characters','tabular','editor','{"tabular":{"page":254}}')""")
            c.execute("DELETE FROM directus_relations WHERE many_field!='identity'")
            c.execute("UPDATE directus_collections SET `group`=NULL,collapse='closed',translations='[]' WHERE sort>=15")
            db.commit()
        configure(self.pool, apply=True)
        configure(self.pool, apply=True)
        with self.pool.lease() as db, db.cursor() as c:
            self.assert_links(c)
            c.execute("SELECT * FROM directus_presets WHERE collection='character_models' ORDER BY id")
            self.assertEqual(c.fetchall(), before)
            c.execute("SELECT `group`,collapse,translations FROM directus_collections WHERE sort>=15 ORDER BY sort")
            rows = c.fetchall()
            self.assertEqual([row[0] for row in rows], [None, "characters", "characters", "characters"])
            self.assertEqual(rows[0][1], "open")
            self.assertEqual([json.loads(row[2])[0]["translation"] for row in rows],
                             ["武将图鉴", "武将模型", "武将属性", "武将技能"])
            c.execute("SELECT field,sort FROM directus_fields WHERE collection='character_models'")
            fields = dict(c)
            self.assertEqual(fields["portrait"], 2)
            self.assertGreater(fields["model_id"], 2)
            self.assertNotIn("skill_1", fields)
            c.execute("SELECT COUNT(*) FROM directus_permissions")
            self.assertEqual(c.fetchone(), (16,))
            c.execute("SELECT COUNT(*) FROM directus_presets")
            self.assertEqual(c.fetchone(), (7,))
            c.execute("SELECT layout,layout_options,layout_query,user FROM directus_presets WHERE collection='characters'")
            for layout, options, query, user in c:
                self.assertEqual(layout, "cards")
                self.assertEqual(json.loads(options)["cards"]["imageSource"], "avatar")
                self.assertEqual(json.loads(query)["cards"]["sort"], ["collection_no"])
                if user:
                    self.assertEqual(json.loads(query)["tabular"]["page"], 254)
            c.execute("SELECT collection FROM directus_collections ORDER BY sort")
            self.assertEqual([name for name, in c], ["story_schedule", "stars", "characters",
                                                     "character_models", "character_parameters", "character_skills"])
