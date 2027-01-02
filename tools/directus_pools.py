"""Register the native draw pool collection, without changing the game schema."""
import argparse
from contextlib import closing
import json
from pathlib import Path

from game import draw_pools as gacha
from database.mysql_store import Pool, TABLES


KINDS = {"stepup": "独立特赏（自动分配编号）", "gold": "金券", "silver": "银券", "black": "黑券",
         "wonder": "神符", "rare": "普通常驻单抽", "rare_10": "普通常驻十连", "absolute": "必得",
         "sengoku": "战国", "sengoku10": "战国十连", "limited_friend": "限定好友", "friend": "好友",
         "box": "活动箱", "boss": "指定首领", "medal": "幻玉", "tough_medal": "强敌幻玉", "paid": "普通订单"}
COLUMNS = ("sequence_no", "kind", "title", "description", "starts_at", "ends_at", "enabled")
LABELS = {"kind": "入口", "title": "卡池名称", "description": "说明", "enabled": "启用开关",
          "starts_at": "开始时间", "ends_at": "结束时间", "sequence_no": "编号"}


def dump(value):
    return json.dumps(value, ensure_ascii=False)


def translations(text):
    return dump([dict(language=lang, translation=text) for lang in ("zh-CN", "en-US")])


def register_field(c, field, label, index):
    choices = [dict(text=title, value=kind) for kind, title in KINDS.items()]
    c.execute("""INSERT INTO directus_fields
        (collection,field,interface,readonly,sort,width,translations,options)
        VALUES ('draw_pool_config',%s,%s,1,%s,'half',%s,%s)""",
        (field, "select-dropdown" if field == "kind" else "input", index, translations(label),
         dump(dict(choices=choices)) if field == "kind" else None))


# 按整组校验权重和版本。修改名单不追溯修改既有凭据，抽取时仍需过滤不可用定义。
# 每池独立维护一组名单和权重，特赏池也须能单独增删改。
def configure(pool, *, apply=False):
    with pool.lease() as db, db.cursor() as c:
        c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()")
        if {t for t, in c if not t.startswith("directus_")} != TABLES:
            raise ValueError("unexpected game tables")
        c.execute("SELECT * FROM draw_pool_config LIMIT 0")
        if {f[0] for f in c.description} != set(COLUMNS):
            raise ValueError("unexpected draw pool columns")
        for table in ("directus_collections", "directus_fields", "directus_permissions", "directus_presets"):
            c.execute(f"SELECT COUNT(*) FROM {table} WHERE collection='draw_pool_config'")
            if c.fetchone()[0]:
                raise ValueError("existing pool metadata in " + table)
        c.execute("""SELECT p.id FROM directus_roles r JOIN directus_access a ON a.role=r.id
            JOIN directus_policies p ON p.id=a.policy WHERE p.app_access=1 AND p.admin_access=0
            AND p.name=r.name AND r.name='游戏管理员'
            AND (SELECT COUNT(*) FROM directus_access b WHERE b.policy=p.id)=1""")
        (policy,), = list(c)
        c.execute("SELECT kind FROM draw_pool_config")
        kinds = [kind for kind, in c]
        if any(kind not in KINDS and not gacha.is_step(kind) for kind in kinds):
            raise ValueError("unexpected pool kind")
        c.execute("SELECT kind FROM draw_rosters")
        if {gacha.roster_kind(k) for k in kinds} - {k for k, in c}:
            raise ValueError("missing roster")
        print("Pools", len(kinds))
        if not apply:
            return
        c.execute("""INSERT INTO directus_collections
            (collection,icon,display_template,translations,accountability,sort)
            VALUES ('draw_pool_config','casino','{{title}} · {{kind}}',%s,NULL,9)""", (translations("卡池管理"),))
        for index, (field, label) in enumerate(LABELS.items(), 1):
            register_field(c, field, label, index)
        for action in ("read", "update", "create", "delete"):
            c.execute("""INSERT INTO directus_permissions (policy,collection,action,fields,permissions)
                         VALUES (%s,'draw_pool_config',%s,'*','{}')""", (policy, action))
        layout = {"tabular": {"fields": ["title", "kind", "enabled", "starts_at", "ends_at"], "sort": ["sequence_no"]}}
        c.execute("""INSERT INTO directus_presets (collection,layout,layout_query)
            VALUES ('draw_pool_config','tabular',%s)""", (dump(layout),))
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool:
        configure(pool, apply=args.apply)
