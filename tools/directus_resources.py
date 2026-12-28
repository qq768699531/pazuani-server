"""Register the model bookmark on character_models and the fixed star mapping."""
import argparse
from contextlib import closing
from pathlib import Path

from database.definitions import STAR_LEVELS
from database.mysql_store import Pool, TABLES
from tools.directus_pools import dump, translations


def configure(pool, *, apply=False):
    with pool.lease() as db, db.cursor() as c:
        c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()")
        if {name for name, in c if not name.startswith("directus_")} != TABLES:
            raise ValueError("unexpected game tables")
        c.execute("""SELECT r.name,p.id FROM directus_roles r
            JOIN directus_access a ON a.role=r.id JOIN directus_policies p ON p.id=a.policy
            WHERE p.app_access=1 AND p.admin_access=0 AND p.name=r.name
            AND (SELECT COUNT(*) FROM directus_access b WHERE b.policy=p.id)=1""")
        policies = [key for name, key in c if name in ("资料编辑", "游戏管理员")]
        if len(set(policies)) != 2:
            raise ValueError("expected dedicated editor and manager policies")
        for table in ("directus_collections", "directus_fields", "directus_permissions", "directus_presets"):
            c.execute(f"SELECT 1 FROM {table} WHERE collection='stars' LIMIT 1")
            if c.fetchone():
                raise ValueError("existing stars metadata in " + table)
        c.execute("""SELECT layout FROM directus_presets WHERE collection='character_models'
                     AND user IS NULL AND role IS NULL AND bookmark IS NULL""")
        if c.fetchone() != ("tabular",):
            raise ValueError("missing character preset")
        c.execute("""SELECT 1 FROM directus_presets WHERE collection='character_models' AND user IS NULL
                     AND role IS NULL AND (bookmark='模型资源' OR layout='pazuani-models')""")
        if c.fetchone():
            raise ValueError("existing model bookmark")
        c.execute("SELECT star_id,star_level FROM stars" + (" FOR UPDATE" if apply else ""))
        current = dict(c.fetchall())
        missing = STAR_LEVELS.keys() - current.keys()
        if not current.items() <= STAR_LEVELS.items() or not missing <= {2, 3}:
            raise ValueError("unexpected star mapping")
        print("Missing star IDs", sorted(missing))
        if not apply:
            return
        for key in sorted(missing):
            c.execute("INSERT INTO stars(star_id,star_level) VALUES (%s,%s)", (key, STAR_LEVELS[key]))
        c.execute("""INSERT INTO directus_collections
            (collection,icon,display_template,translations,accountability,sort)
            VALUES ('stars','star','★{{star_level}} · ID {{star_id}}',%s,NULL,14)""", (translations("星级"),))
        for index, (field, label) in enumerate([("star_id", "星级 ID"), ("star_level", "显示星数")], 1):
            c.execute("""INSERT INTO directus_fields
                (collection,field,interface,readonly,sort,width,translations,note)
                VALUES ('stars',%s,'input',1,%s,'half',%s,%s)""",
                      (field, index, translations(label), "固定映射。修改武将星级请进入武将资料。"))
        for policy in policies:
            c.execute("""INSERT INTO directus_permissions (policy,collection,action,fields,permissions)
                         VALUES (%s,'stars','read','*','{}')""", (policy,))
        layout = {"tabular": {"fields": ["star_id", "star_level"], "sort": ["star_level"]}}
        c.execute("""INSERT INTO directus_presets (collection,layout,layout_query)
                     VALUES ('stars','tabular',%s)""", (dump(layout),))
        c.execute("""INSERT INTO directus_presets (collection,bookmark,icon,layout)
                     VALUES ('character_models','模型资源','photo_library','pazuani-models')""")
        print("Model bookmark", c.lastrowid)
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool:
        configure(pool, apply=args.apply)
