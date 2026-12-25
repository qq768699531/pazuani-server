"""Register the native character form in an existing shared Directus database."""
import argparse
from contextlib import closing
import json
from pathlib import Path

from database.mysql_store import Pool, TABLES
from game.character_collection import COSTUME_OFFSET

FIELDS = {
    "id": "武将 ID", "name": "武将名称", "collection_no": "图鉴号", "star_id": "星级 ID",
    "model_id": "模型 ID", "attribute": "属性编号", "grace_max": "加护槽上限",
    "skill_1": "常时技能 ID", "skill_2": "技能 2 ID", "skill_3": "技能 3 ID", "skill_4": "技能 4 ID",
    "em_geo": "必杀类型编号", "em_spattribute": "必杀属性", "em_spaticonid": "必杀图标 ID",
    "em_spateffectid": "必杀特效 ID", "em_maxlv": "等级上限", "cost": "消耗",
    "em_hpmini": "初始生命", "em_hpmax": "最大生命", "em_hprate": "生命成长率",
    "em_atmini": "初始攻击", "em_atmax": "最大攻击", "em_atrate": "攻击成长率",
    "em_remini": "初始回复", "em_remax": "最大回复", "em_rerate": "回复成长率", "em_defrate": "防御成长率",
    "awake_lv": "初始觉醒等级", "awake_cost": "觉醒消耗", "awake_hp_up": "觉醒生命加成",
    "awake_atk_up": "觉醒攻击加成", "awake_rec_up": "觉醒回复加成",
    "awake_model_id": "觉醒模型 ID", "collection_visible": "历史标记", "form_revision": "保存版本",
}
COLUMNS = ("id", "name", "collection_no", "star_id", "model_id", "awake_model_id", "collection_visible")
NOTES = {"grace_max": "可填 0、1、2，清空移除单独配置。", "attribute": "属性编号 0–4。",
         "em_geo": "下列四个必杀参数仅覆盖本武将，类型编号为索引加一。",
         "model_id": "需有完整资源。已有玩家或抽取历史时禁止更换。",
         "skill_1": "请在技能集合核对编号，四个槽位独立保存。", "collection_no": "仅填写资料已核实的图鉴号。"}


def configure(pool, *, apply=False):
    with pool.lease() as db, db.cursor() as c:
        c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()")
        if {name for name, in c if not name.startswith("directus_")} != TABLES:
            raise ValueError("unexpected game tables")
        c.execute("SELECT * FROM characters LIMIT 0")
        if {f[0] for f in c.description} != set(COLUMNS):
            raise ValueError("unexpected characters columns")
        for table in ("directus_collections", "directus_fields", "directus_permissions", "directus_presets"):
            c.execute(f"SELECT COUNT(*) FROM {table} WHERE collection='characters'")
            if c.fetchone()[0]:
                raise ValueError("existing character configuration in " + table)
        c.execute("""SELECT r.name,p.id FROM directus_roles r JOIN directus_access a ON a.role=r.id
            JOIN directus_policies p ON p.id=a.policy WHERE p.app_access=1 AND p.admin_access=0
            AND p.name=r.name AND (SELECT COUNT(*) FROM directus_access b WHERE b.policy=p.id)=1""")
        policies = [(name, policy) for name, policy in c if name in ("资料编辑", "游戏管理员")]
        if len(policies) != 2 or len(dict(policies)) != 2:
            raise ValueError("expected two dedicated editor policies")
        c.execute("SELECT COUNT(*) FROM characters WHERE id<%s AND model_id<%s", (COSTUME_OFFSET, COSTUME_OFFSET))
        print("Non-costume definitions:", c.fetchone()[0])
        if not apply:
            return

        def labels(text):
            return json.dumps([dict(language=lang, translation=text) for lang in ("zh-CN", "en-US")])

        c.execute("""INSERT INTO directus_collections
            (collection,icon,display_template,translations,accountability,sort)
            VALUES ('characters','person','{{collection_no}} · {{name}}',%s,NULL,7)""", (labels("武将资料"),))
        for index, (key, label) in enumerate(FIELDS.items(), 1):
            hidden = key in ("form_revision", "collection_visible")
            fixed = hidden or key in ("id", "awake_model_id")
            interface = "pazuani-item-identity" if key == "id" else "input"
            c.execute("""INSERT INTO directus_fields
                (collection,field,special,interface,readonly,hidden,sort,width,translations,required,note)
                VALUES ('characters',%s,%s,%s,%s,%s,%s,'half',%s,%s,%s)""",
                      (key, None if key in COLUMNS else "alias,no-data", interface, fixed, hidden, index,
                       labels(label), not fixed and key != "grace_max", NOTES.get(key)))
        scope = json.dumps({"_and": [{key: {"_lt": COSTUME_OFFSET}} for key in ("id", "model_id")]})
        for _, policy in policies:
            for action in ("read", "update"):
                c.execute("""INSERT INTO directus_permissions (policy,collection,action,fields,permissions)
                    VALUES (%s,'characters',%s,%s,%s)""", (policy, action, "*", "{}"))
        layout = {"tabular": {"fields": COLUMNS[:5], "sort": ["collection_no"]}}
        c.execute("""INSERT INTO directus_presets (collection,layout,layout_query,filter)
            VALUES ('characters','tabular',%s,%s)""", (json.dumps(layout), scope))
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool:
        configure(pool, apply=args.apply)
