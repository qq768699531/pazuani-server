"""Register existing ability tables in Studio. No schema changes or game rule edits."""
import argparse
from contextlib import closing
import json
from pathlib import Path

from game import definition_edits as admin_definitions
from database import definition_fields
from database.mysql_store import Pool, Session, TABLES

TEXT = ("name", "description")
COLLECTIONS = {
    "skill_type_labels": ("技能类型", "category", ("type_index", *TEXT)),
    "skills": ("技能", "auto_awesome", ("id", *TEXT, "effect_id")),
    "skill_effects": ("技能效果", "tune", ("id", *definition_fields.SKILL)),
    "specials": ("必杀", "bolt", ("id", *TEXT, "effect_id")),
    "special_effects": ("必杀效果", "tune", ("id", *definition_fields.SPECIAL)),
}
EXCLUDED = sorted(TABLES - {"item_master"} - COLLECTIONS.keys())
LABELS = {"id": "编号", "type_index": "类型索引", "effect_id": "关联效果", "name": "名称",
          "description": "说明", "em_cnattypeid": "技能类型编号", "em_geo": "必杀类型编号",
          "em_spattribute": "必杀属性", "em_spaticonid": "图标编号", "em_spateffectid": "特效编号"}


def translations(name):
    return json.dumps([dict(language=lang, translation=name) for lang in ("zh-CN", "en-US")])


def register(cur, collection, sort, policies):
    name, icon, fields = COLLECTIONS[collection]
    primary = fields[0]
    template = "{{" + primary + "}}" + (" · {{name}}" if "name" in fields else "")
    cur.execute("""INSERT INTO directus_collections
        (collection,icon,display_template,translations,accountability,sort)
        VALUES (%s,%s,%s,%s,NULL,%s)""", (collection, icon, template, translations(name), sort))
    for index, field in enumerate(fields, 1):
        fixed = field in (primary, "effect_id")
        interface = "input-multiline" if field == "description" else "input"
        if field == ("effect_id" if "effect_id" in fields else primary):
            interface = "pazuani-item-identity"
        options = {}
        note = None
        if field in TEXT:
            options["maxLength"] = 100 if field == "name" else 1000
        if field == "em_cnattypeid":
            note = "常规编号为类型索引加 1。0 和 10000 按游戏特殊规则处理。"
        if field == "effect_id":
            note = "修改效果会影响引用同一效果的全部资料。"
        required = not fixed and not (collection == "skill_type_labels" and field == "description")
        cur.execute("""INSERT INTO directus_fields
            (collection,field,interface,readonly,sort,width,translations,options,required,note)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (collection, field, interface, fixed, index, "full" if field in TEXT else "half",
             translations(LABELS.get(field, field)), json.dumps(options), required, note))
    for policy in policies:
        for action in ("read", "update"):
            cur.execute("""INSERT INTO directus_permissions (policy,collection,action,fields,permissions)
                           VALUES (%s,%s,%s,'*','{}')""", (policy, collection, action))
    layout = {"tabular": {"fields": fields[:5], "sort": [primary]}}
    cur.execute("""INSERT INTO directus_presets (collection,layout,layout_query)
                   VALUES (%s,'tabular',%s)""", (collection, json.dumps(layout)))


# 直接编辑只适合有单主键、字段权限明确的定义。联合主键或跨表约束需由业务入口处理。
def configure(pool, *, apply=False):
    with pool.lease() as db, db.cursor() as cur:
        cur.execute("""SELECT r.name,p.id FROM directus_roles r
            JOIN directus_access a ON a.role=r.id JOIN directus_policies p ON p.id=a.policy
            WHERE p.app_access=1 AND p.admin_access=0 AND p.name=r.name
              AND (SELECT COUNT(*) FROM directus_access b WHERE b.policy=p.id)=1""")
        policies = [policy for name, policy in cur if name in ("资料编辑", "游戏管理员")]
        if len(set(policies)) != 2:
            raise ValueError("expected two dedicated editor policies")
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()")
        if {name for name, in cur if not name.startswith("directus_")} != TABLES:
            raise ValueError("review exclusion list before publishing new tables")
        for table in ("directus_collections", "directus_fields", "directus_permissions", "directus_presets"):
            cur.execute(f"SELECT DISTINCT collection FROM {table}")
            if {name for name, in cur}.intersection(COLLECTIONS):
                raise ValueError("existing configuration in " + table)
        cur.execute("SELECT type_index FROM skill_types ORDER BY type_index FOR UPDATE")
        indexes = [i for i, in cur]
        cur.execute("SELECT type_index FROM skill_type_labels FOR UPDATE")
        existing = {i for i, in cur}
        if not existing.issubset(indexes) or not indexes:
            raise ValueError("invalid skill type references")
        # Use exactly the existing admin library labels. Preserve any previous edits.
        rows = admin_definitions._type_rows(Session(db), indexes)
        missing = [(r["id"], r["name"], r["description"]) for r in rows if r["id"] not in existing]
        print("Existing types:", len(rows), "labels to materialize:", len(missing))
        if apply:
            if missing:
                cur.executemany("INSERT INTO skill_type_labels(type_index,name,description) VALUES (%s,%s,%s)", missing)
            for index, collection in enumerate(COLLECTIONS, 2):
                register(cur, collection, index, policies)
            db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool:
        configure(pool, apply=args.apply)
