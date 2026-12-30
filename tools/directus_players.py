"""Register the read-only native saves collection and manager layout. No game DDL."""
import argparse
from contextlib import closing
from pathlib import Path
from database.mysql_store import Pool, TABLES
from tools.directus_pools import translations, dump


# 原生列表只读。涉及余额、库存和关联行的操作交给业务事务，不能通过逐字段写入绕过版本检查。
# 玩家列表和分组编辑区分栏。切换玩家或标签前等待保存队列完成。
def configure(pool, *, apply=False):
    with pool.lease() as db, db.cursor() as c:
        c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()")
        if {t for t, in c if not t.startswith("directus_")} != TABLES:
            raise ValueError("unexpected game tables")
        c.execute("SELECT * FROM player_saves LIMIT 0")
        if {f[0] for f in c.description} != {"user_id", "character_id"}:
            raise ValueError("unexpected save columns")
        for table in ("directus_collections", "directus_fields", "directus_permissions", "directus_presets"):
            c.execute(f"SELECT COUNT(*) FROM {table} WHERE collection='player_saves'")
            if c.fetchone()[0]:
                raise ValueError("existing player metadata in " + table)
        c.execute("""SELECT p.id FROM directus_roles r JOIN directus_access a ON a.role=r.id
            JOIN directus_policies p ON p.id=a.policy WHERE p.app_access=1 AND p.admin_access=0
            AND p.name=r.name AND r.name='游戏管理员'
            AND (SELECT COUNT(*) FROM directus_access b WHERE b.policy=p.id)=1""")
        (policy,), = list(c)
        c.execute("SELECT COUNT(*) FROM player_saves")
        print("Saves", c.fetchone()[0])
        if not apply:
            return
        c.execute("""INSERT INTO directus_collections
            (collection,icon,display_template,translations,accountability,sort)
            VALUES ('player_saves','manage_accounts','{{user_id}}',%s,NULL,10)""", (translations("玩家管理"),))
        for index, (field, label) in enumerate([("user_id", "存档 ID"), ("character_id", "初始武将 ID")], 1):
            c.execute("""INSERT INTO directus_fields
                (collection,field,interface,readonly,sort,width,translations)
                VALUES ('player_saves',%s,'input',1,%s,'half',%s)""", (field, index, translations(label)))
        c.execute("""INSERT INTO directus_permissions (policy,collection,action,fields,permissions)
                     VALUES (%s,'player_saves','read','*','{}')""", (policy,))
        layout = {"tabular": {"fields": ["user_id", "character_id"], "sort": ["user_id"]}}
        c.execute("""INSERT INTO directus_presets (collection,layout,layout_query)
            VALUES ('player_saves','pazuani-players',%s)""", (dump(layout),))
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool:
        configure(pool, apply=args.apply)
