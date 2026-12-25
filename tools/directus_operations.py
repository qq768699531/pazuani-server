"""Provision three operations collections. DDL runs only with explicit --apply."""
import argparse
from contextlib import closing
from pathlib import Path

from database.mysql_store import Pool, TABLES
from tools.directus_pools import dump, translations

KEYS = {"chara_boost": ("chara_id", "start_date"), "login_rewards": ("period", "ordinal")}
CONFIG = {
    "chara_boost": ("武将加成", "trending_up", ["chara_id", "start_date", "end_date", "atk_rate"]),
    "login_rewards": ("登录奖励", "calendar_month", ["period", "ordinal", "kind", "amount"]),
    "gift_campaigns": ("礼包管理", "redeem", ["title", "kind", "starts", "ends", "offline_days"]),
}
LABELS = dict(id="编号", chara_id="武将 ID", start_date="开始时间", end_date="结束时间", atk_rate="攻击倍率",
              normal_stage="普通关卡", bigboss_stage="讨伐", survival_stage="生存", tough_enemy_stage="强敌",
              period="月份", ordinal="登录次数", kind="类型", amount="数量", revision="版本", title="标题",
              msg="消息", starts="开始时间", ends="结束时间", offline_days="离线天数", position_no="顺序")


def needs_migration(cur, table):
    cur.execute("""SELECT index_name,column_name FROM information_schema.statistics
        WHERE table_schema=DATABASE() AND table_name=%s AND non_unique=0 ORDER BY seq_in_index""", (table,))
    indexes = {}
    for name, field in cur:
        indexes.setdefault(name, []).append(field)
    cur.execute("""SELECT extra FROM information_schema.columns
        WHERE table_schema=DATABASE() AND table_name=%s AND column_name='id'""", (table,))
    identity = cur.fetchone()
    keys = KEYS.get(table)
    if keys and indexes.get("PRIMARY") == list(keys) and identity is None:
        cur.execute("""SELECT COUNT(*) FROM information_schema.key_column_usage
            WHERE referenced_table_schema=DATABASE() AND referenced_table_name=%s""", (table,))
        if cur.fetchone()[0]:
            raise ValueError("foreign key references " + table)
        return True
    if indexes.get("PRIMARY") != ["id"] or (keys and (
            list(keys) not in indexes.values() or identity != ("auto_increment",))):
        raise ValueError("unexpected keys for " + table)
    return False


def migrate(cur, table):
    if table not in KEYS:
        raise ValueError("unexpected migration target")
    if needs_migration(cur, table):
        columns = ",".join(KEYS[table])
        cur.execute(f"""ALTER TABLE {table} DROP PRIMARY KEY,
            ADD COLUMN id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY FIRST,
            ADD UNIQUE KEY uq_{table} ({columns})""")
        if needs_migration(cur, table):
            raise ValueError("identity migration failed")


def configure(pool, *, apply=False):
    with pool.lease() as db, db.cursor() as c:
        c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()")
        if {t for t, in c if not t.startswith("directus_")} != TABLES:
            raise ValueError("unexpected game tables")
        c.execute("""SELECT p.id FROM directus_roles r JOIN directus_access a ON a.role=r.id
            JOIN directus_policies p ON p.id=a.policy WHERE p.app_access=1 AND p.admin_access=0
            AND p.name=r.name AND r.name='游戏管理员'
            AND (SELECT COUNT(*) FROM directus_access b WHERE b.policy=p.id)=1""")
        (policy,), = list(c)
        for table in CONFIG:
            for meta in ("collections", "fields", "permissions", "presets"):
                c.execute(f"SELECT 1 FROM directus_{meta} WHERE collection=%s LIMIT 1", (table,))
                if c.fetchone():
                    raise ValueError("existing metadata for " + table)
            print(table, "migrate" if needs_migration(c, table) else "ready")
        if not apply:
            return
        # MySQL DDL commits independently. Check both keys before registering any metadata.
        for table in KEYS:
            migrate(c, table)
        for index, (table, (name, icon, columns)) in enumerate(CONFIG.items(), 11):
            c.execute("""INSERT INTO directus_collections
                (collection,icon,display_template,translations,accountability,sort)
                VALUES (%s,%s,'{{id}}',%s,NULL,%s)""", (table, icon, translations(name), index))
            c.execute(f"SELECT * FROM {table} LIMIT 0")
            for pos, (field, *_) in enumerate(c.description, 1):
                c.execute("""INSERT INTO directus_fields
                    (collection,field,interface,readonly,hidden,sort,width,translations)
                    VALUES (%s,%s,'input',1,%s,%s,'half',%s)""",
                          (table, field, field == "revision", pos, translations(LABELS[field])))
            c.execute("""INSERT INTO directus_permissions (policy,collection,action,fields,permissions)
                         VALUES (%s,%s,'read','*','{}')""", (policy, table))
            layout = {"tabular": {"fields": columns, "sort": columns[:2]}}
            c.execute("""INSERT INTO directus_presets (collection,layout,layout_query)
                VALUES (%s,'pazuani-operations',%s)""", (table, dump(layout)))
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool:
        configure(pool, apply=args.apply)
