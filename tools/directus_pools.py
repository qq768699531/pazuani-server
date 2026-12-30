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
          "cost": "抽取消耗", "starts_at": "开始时间", "ends_at": "结束时间", "daily_free": "每日免费单抽次数",
          "price": "首领价格", "stock": "首领 stock", "sequence_no": "武将名单与权重",
          "entries": "名单", "form_revision": "保存版本", "conflicts": "共用入口", "empty": "无可用成员"}
NOTES = {"kind": "新增特赏会分配新编号。固定入口仅可在删除后重建。新建卡池默认关闭。",
         "starts_at": "Unix 时间戳（秒），留空不限。", "ends_at": "Unix 时间戳（秒），留空不限。",
         "sequence_no": "权重为 1 至 1000000 的整数，活动箱固定为 1。清空名单会关闭关联卡池。百分比为名单权重占比。"}


def dump(value):
    return json.dumps(value, ensure_ascii=False)


def translations(text):
    return dump([dict(language=lang, translation=text) for lang in ("zh-CN", "en-US")])


def register_field(c, field, label, index):
    interface, options, conditions = "input", {}, []
    fixed = field in ("cost", "sequence_no", "form_revision", "entries", "conflicts", "empty")
    if field == "kind":
        interface = "select-dropdown"
        options = dict(choices=[dict(text=title, value=kind) for kind, title in KINDS.items()])
        conditions.append(dict(name="入口固定", rule={"sequence_no": {"_nnull": True}},
                               readonly=True, options={"allowOther": True}))
    elif field == "enabled":
        interface = "select-dropdown"
        options = dict(choices=[dict(text="关闭", value=0), dict(text="启用", value=1)])
    elif field == "description":
        interface, options = "input-multiline", {"maxLength": 1000}
    elif field == "title":
        options = {"maxLength": 100}
    elif field == "sequence_no":
        interface = "pazuani-item-identity"
    if field not in ("kind", "title"):
        conditions.append(dict(name="创建后配置", rule={"sequence_no": {"_null": True}}, hidden=True))
    if field in ("price", "stock"):
        conditions.append(dict(name="仅首领", rule={"kind": {"_neq": "boss"}}, hidden=True))
    if field == "daily_free":
        conditions.append(dict(name="仅支持免费单抽的入口", rule={"daily_free": {"_null": True}}, hidden=True))
    c.execute("""INSERT INTO directus_fields
        (collection,field,special,interface,readonly,hidden,sort,width,translations,required,options,note,conditions)
        VALUES ('draw_pool_config',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
              (field, None if field in COLUMNS else "alias,no-data", interface, fixed,
               field in ("form_revision", "entries", "conflicts", "empty"), index,
               "full" if field in ("sequence_no", "description") else "half", translations(label),
               field in ("kind", "title"), dump(options), NOTES.get(field), dump(conditions)))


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
