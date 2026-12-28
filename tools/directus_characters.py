"""Install the four character collections or split the combined Studio form."""
import argparse
from contextlib import closing
import json
from pathlib import Path

from database.mysql_store import Pool, TABLES, directus_table
from game.character_collection import AWAKENING_ONLY_MODELS, SPECIAL_ART_START

FIELDS = {
    "id": "武将 ID", "name": "武将名称", "collection_no": "图鉴号", "star_id": "星级 ID",
    "model_id": "基础模型 ID", "attribute": "属性编号",
    "awake_model_id": "觉醒模型 ID", "costume_model_id": "换装模型 ID",
    "grace_max": "加护槽上限",
    "skill_1": "常时技能 ID", "skill_2": "技能 2 ID", "skill_3": "技能 3 ID", "skill_4": "技能 4 ID",
    "em_geo": "必杀类型编号", "em_spattribute": "必杀属性", "em_spaticonid": "必杀图标 ID",
    "em_spateffectid": "必杀特效 ID", "em_maxlv": "等级上限", "cost": "消耗",
    "em_hpmini": "初始生命", "em_hpmax": "最大生命", "em_hprate": "生命成长率",
    "em_atmini": "初始攻击", "em_atmax": "最大攻击", "em_atrate": "攻击成长率",
    "em_remini": "初始回复", "em_remax": "最大回复", "em_rerate": "回复成长率", "em_defrate": "防御成长率",
    "awake_lv": "初始觉醒等级", "awake_cost": "觉醒消耗", "awake_hp_up": "觉醒生命加成",
    "awake_atk_up": "觉醒攻击加成", "awake_rec_up": "觉醒回复加成",
    "special_id": "必杀 ID", "form_revision": "保存版本",
}
COLUMNS = ("id", "model_id", "awake_model_id", "costume_model_id")
NOTES = {"grace_max": "可填 0、1、2，清空移除单独配置。", "attribute": "属性编号 0–4。",
         "em_geo": "下列四个必杀参数仅覆盖本武将，类型编号为索引加一。",
         "model_id": "需有完整资源。已有玩家或抽取历史时禁止更换。",
         "awake_model_id": "无觉醒立绘填 0。只有已核实触发等级的模型会在游戏中显示。",
         "costume_model_id": "已核实的可选外观，清空移除配置。玩家当前选择另存。",
         "skill_1": "从技能表选择已有技能，四个槽位独立保存。", "collection_no": "仅填写资料已核实的图鉴号。"}


def character_filters():
    return [{"id": {"_lt": SPECIAL_ART_START}}, {"model_id": {"_lt": SPECIAL_ART_START}},
            {"model_id": {"_nin": sorted(AWAKENING_ONLY_MODELS)}}]


SHARED = ("id", "name", "collection_no")
SKILLS = ("special_id", "skill_1", "skill_2", "skill_3", "skill_4",
          "em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid")
PARAMETERS = ("attribute", "grace_max", "cost", "em_maxlv", "em_hpmini", "em_hpmax", "em_hprate",
              "em_atmini", "em_atmax", "em_atrate", "em_remini", "em_remax", "em_rerate", "em_defrate",
              "awake_lv", "awake_cost", "awake_hp_up", "awake_atk_up", "awake_rec_up")
COLLECTIONS = {
    "characters": ("武将图鉴", "badge", ("star_id",)),
    "character_models": ("武将模型", "person", COLUMNS[1:]),
    "character_parameters": ("武将属性", "tune", PARAMETERS),
    "character_skills": ("武将技能", "auto_awesome", SKILLS),
}


def labels(text):
    return json.dumps([dict(language=lang, translation=text) for lang in ("zh-CN", "en-US")])


def register(c, collection, columns, policies, scope, existing):
    name, icon, fields = COLLECTIONS[collection]
    model = collection == "character_models"
    template = "{{identity.collection_no}} · {{identity.name}}" if model else "{{collection_no}} · {{name}}"
    # Existing native collections through stars occupy positions 1–14.
    sort = 15 + list(COLLECTIONS).index(collection)
    offset = 0
    if collection in existing:
        c.execute("""UPDATE directus_collections SET hidden=0,icon=%s,display_template=%s,
                     translations=%s,sort=%s WHERE collection=%s""", (icon, template, labels(name), sort, collection))
        if model:
            # Remove only fields managed by the old combined form. Keep the file fields and identity.
            c.execute("DELETE FROM directus_fields WHERE collection=%s AND field IN %s", (collection, tuple(FIELDS)))
            c.execute("SELECT MAX(sort) FROM directus_fields WHERE collection=%s AND special='file'", (collection,))
            offset = c.fetchone()[0] or 0
    else:
        c.execute("""INSERT INTO directus_collections
            (collection,icon,display_template,translations,accountability,sort,hidden)
            VALUES (%s,%s,%s,%s,NULL,%s,0)""", (collection, icon, template, labels(name), sort))
    visible = (*SHARED, *fields, "form_revision")
    for index, key in enumerate((*visible, *sorted(columns.difference(visible))), 1):
        hidden = key not in visible or key == "form_revision"
        fixed = hidden or key in ("id", "special_id") or (key in SHARED and collection != "characters")
        # Studio suppresses no-data columns even when a read hook supplies their values.
        special = None if key in columns else ("alias" if key in SHARED else "alias,no-data")
        interface = "pazuani-item-identity" if key == "id" else "input"
        c.execute("""INSERT INTO directus_fields
            (collection,field,special,interface,readonly,hidden,sort,width,translations,required,note)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                  (collection, key, special, interface, fixed, hidden,
                   index + offset, "full" if key == "id" else "half", labels(FIELDS[key]) if not hidden else None,
                   not fixed and key not in ("grace_max", "costume_model_id"), None if fixed else NOTES.get(key)))
    for policy in policies:
        for action in ("read", "update"):
            if collection in existing and (model or action == "read"):
                continue
            c.execute("""INSERT INTO directus_permissions (policy,collection,action,fields,permissions)
                         VALUES (%s,%s,%s,'*','{}')""", (policy, collection, action))
    if model and existing:
        return
    listing = ["id", "identity.name", "model_id"] if model else [*SHARED, *fields[:4]]
    if collection == "character_parameters":
        listing = [*SHARED, "cost", "em_maxlv"]
    layout = {"tabular": {"fields": listing, "sort": ["identity.collection_no" if model else "id"]}}
    c.execute("""INSERT INTO directus_presets (collection,layout,layout_query,filter)
        VALUES (%s,'tabular',%s,%s)""", (collection, json.dumps(layout),
                                       json.dumps({"_and": character_filters() if model else scope})))


# These columns store actual target keys. em_cnattypeid and em_geo are encoded
# protocol values (including special cases), not keys into the type tables.
RELATIONS = {
    ("characters", "star_id"): "stars",
    ("character_skills", "special_id"): "specials",
    **{("character_skills", f"skill_{i}"): "skills" for i in range(1, 5)},
    ("skills", "effect_id"): "skill_effects",
    ("specials", "effect_id"): "special_effects",
}


def register_links(c):
    for (table, field), target in RELATIONS.items():
        c.execute("SELECT one_collection FROM directus_relations WHERE many_collection=%s AND many_field=%s",
                  (table, field))
        rows = c.fetchall()
        if not rows:
            c.execute("INSERT INTO directus_relations (many_collection,many_field,one_collection) VALUES (%s,%s,%s)",
                      (table, field, target))
        elif rows != ((target,),):
            raise ValueError(f"unexpected relation on {table}.{field}")
        if field == "effect_id":
            # Keep the read-only effect link that carries the ability form snapshot.
            c.execute("UPDATE directus_fields SET special='m2o' WHERE collection=%s AND field=%s", (table, field))
        else:
            template = "★{{star_level}} · ID {{star_id}}" if target == "stars" else "{{id}} · {{name}}"
            options = dict(template=template, enableCreate=False, enableLink=True)
            c.execute("""UPDATE directus_fields SET special='m2o',interface='select-dropdown-m2o',
                         options=%s,display='related-values',display_options=%s WHERE collection=%s AND field=%s""",
                      (json.dumps(options), json.dumps(dict(template=template)), table, field))


def catalog_views(c):
    # The gallery is an alternate layout of the same collection.
    c.execute("""DELETE FROM directus_presets WHERE collection='character_models' AND user IS NULL
                 AND role IS NULL AND bookmark='模型资源' AND layout='pazuani-models'""")
    c.execute("""SELECT id,layout_options,layout_query FROM directus_presets
                 WHERE collection='characters' AND bookmark IS NULL FOR UPDATE""")
    for key, options, query in c.fetchall():
        options = json.loads(options or "{}")
        query = json.loads(query or "{}")
        if options.get("cards", {}).get("imageSource") == "avatar":
            continue
        options["cards"] = dict(imageSource="avatar", imageFit="contain", title="{{name}}",
                                subtitle="图鉴 {{collection_no}} · ★{{star_id.star_level}}")
        query.setdefault("cards", {}).setdefault("sort", ["collection_no"])
        c.execute("""UPDATE directus_presets SET layout='cards',layout_options=%s,layout_query=%s
                     WHERE id=%s""", (json.dumps(options), json.dumps(query), key))


def group_catalog(c):
    catalog_views(c)
    register_links(c)
    # The parent remains a real collection, so clicking it still opens the book.
    for table, (title, _, _) in COLLECTIONS.items():
        parent = None if table == "characters" else "characters"
        c.execute("""UPDATE directus_collections SET `group`=%s,collapse='open',translations=%s
                     WHERE collection=%s""", (parent, labels(title), table))


def configure(pool, *, apply=False):
    with pool.lease() as db, db.cursor() as c:
        c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()")
        if {name for name, in c if not directus_table(name)} != TABLES:
            raise ValueError("unexpected game tables")
        columns = {}
        for table in COLLECTIONS:
            c.execute(f"SELECT * FROM {table} LIMIT 0")
            columns[table] = {f[0] for f in c.description}
        if columns["character_models"] != set(COLUMNS):
            raise ValueError("unexpected character_models columns")
        c.execute("""SELECT r.name,p.id FROM directus_roles r JOIN directus_access a ON a.role=r.id
            JOIN directus_policies p ON p.id=a.policy WHERE p.app_access=1 AND p.admin_access=0
            AND p.name=r.name AND (SELECT COUNT(*) FROM directus_access b WHERE b.policy=p.id)=1""")
        policies = [(name, policy) for name, policy in c if name in ("资料编辑", "游戏管理员")]
        if len(policies) != 2 or len(dict(policies)) != 2:
            raise ValueError("expected two dedicated editor policies")
        c.execute("SELECT collection FROM directus_collections WHERE collection IN %s", (tuple(COLLECTIONS),))
        existing = {name for name, in c}
        if existing not in (set(), {"characters", "character_models"}, set(COLLECTIONS)):
            raise ValueError("unexpected partial character configuration")
        c.execute("SELECT policy,collection,action FROM directus_permissions WHERE collection IN %s",
                  (tuple(COLLECTIONS),))
        expected = [(policy, table, action) for _, policy in policies for table in existing
                    for action in ("read", "update")
                    if not (len(existing) == 2 and table == "characters" and action == "update")]
        if sorted(c.fetchall()) != sorted(expected):
            raise ValueError("unexpected character permissions")
        if existing == set(COLLECTIONS):
            print("Group character collections under the catalog")
            if apply:
                group_catalog(c)
                db.commit()
            return
        if existing:
            c.execute("""SELECT identity FROM character_models LIMIT 0""")
            c.execute("""SELECT one_collection FROM directus_relations WHERE many_collection='character_models'
                         AND many_field='identity'""")
            if c.fetchall() != (("characters",),):
                raise ValueError("expected character identity relation")
        print("Upgrade character metadata" if existing else "Install character collections")
        # The other tables have no model_id. Project excluded model IDs onto character IDs.
        c.execute("SELECT id,model_id FROM character_models ORDER BY id")
        excluded = [key for key, model in c if key < SPECIAL_ART_START
                    and (model >= SPECIAL_ART_START or model in AWAKENING_ONLY_MODELS)]
        scope = [{"id": {"_lt": SPECIAL_ART_START}}]
        if excluded:
            scope.append({"id": {"_nin": excluded}})
        if not apply:
            return
        if not existing:
            c.execute("ALTER TABLE character_models ADD COLUMN identity BIGINT GENERATED ALWAYS AS (id) VIRTUAL INVISIBLE")
            c.execute("""INSERT INTO directus_fields (collection,field,special,interface,readonly,hidden)
                         VALUES ('character_models','identity','m2o','select-dropdown-m2o',1,1)""")
            c.execute("""INSERT INTO directus_relations (many_collection,many_field,one_collection)
                         VALUES ('character_models','identity','characters')""")
        for table in COLLECTIONS:
            register(c, table, columns[table], dict(policies).values(), scope, existing)
        group_catalog(c)
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool:
        configure(pool, apply=args.apply)
