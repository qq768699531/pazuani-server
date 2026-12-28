"""Register the native character form in an existing shared Directus database."""
import argparse
from contextlib import closing
import json
from pathlib import Path

from database.mysql_store import Pool, TABLES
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
    "collection_visible": "历史标记", "form_revision": "保存版本",
}
COLUMNS = ("id", "model_id", "awake_model_id", "costume_model_id")
NOTES = {"grace_max": "可填 0、1、2，清空移除单独配置。", "attribute": "属性编号 0–4。",
         "em_geo": "下列四个必杀参数仅覆盖本武将，类型编号为索引加一。",
         "model_id": "需有完整资源。已有玩家或抽取历史时禁止更换。",
         "awake_model_id": "无觉醒立绘填 0。只有已核实触发等级的模型会在游戏中显示。",
         "costume_model_id": "已核实的可选外观，清空移除配置。玩家当前选择另存。",
         "skill_1": "请在技能集合核对编号，四个槽位独立保存。", "collection_no": "仅填写资料已核实的图鉴号。"}


def character_filters():
    return [{"id": {"_lt": SPECIAL_ART_START}}, {"model_id": {"_lt": SPECIAL_ART_START}},
            {"model_id": {"_nin": sorted(AWAKENING_ONLY_MODELS)}}]


def configure(pool, *, apply=False):
    with pool.lease() as db, db.cursor() as c:
        c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()")
        if {name for name, in c if not name.startswith("directus_")} != TABLES:
            raise ValueError("unexpected game tables")
        c.execute("SELECT * FROM character_models LIMIT 0")
        if {f[0] for f in c.description} != set(COLUMNS):
            raise ValueError("unexpected character_models columns")
        for table in ("directus_collections", "directus_fields", "directus_permissions", "directus_presets"):
            c.execute(f"SELECT COUNT(*) FROM {table} WHERE collection IN ('characters','character_models')")
            if c.fetchone()[0]:
                raise ValueError("existing character configuration in " + table)
        c.execute("""SELECT r.name,p.id FROM directus_roles r JOIN directus_access a ON a.role=r.id
            JOIN directus_policies p ON p.id=a.policy WHERE p.app_access=1 AND p.admin_access=0
            AND p.name=r.name AND (SELECT COUNT(*) FROM directus_access b WHERE b.policy=p.id)=1""")
        policies = [(name, policy) for name, policy in c if name in ("资料编辑", "游戏管理员")]
        if len(policies) != 2 or len(dict(policies)) != 2:
            raise ValueError("expected two dedicated editor policies")
        c.execute("SELECT COUNT(*) FROM character_models")
        print("Character model rows:", c.fetchone()[0])
        if not apply:
            return

        def labels(text):
            return json.dumps([dict(language=lang, translation=text) for lang in ("zh-CN", "en-US")])

        # Directus cards require a file field on their own collection. Link
        # identity for titles and sorting without persisting duplicate names.
        c.execute("ALTER TABLE character_models ADD COLUMN identity BIGINT GENERATED ALWAYS AS (id) VIRTUAL INVISIBLE")
        c.execute("""INSERT INTO directus_collections (collection,hidden,accountability)
                     VALUES ('characters',1,NULL)""")
        c.execute("""INSERT INTO directus_collections
            (collection,icon,display_template,translations,accountability,sort)
            VALUES ('character_models','person','{{identity.collection_no}} · {{identity.name}}',%s,NULL,7)""", (labels("武将资料"),))
        c.execute("""INSERT INTO directus_fields (collection,field,special,interface,readonly,hidden)
                     VALUES ('character_models','identity','m2o','select-dropdown-m2o',1,1)""")
        c.execute("""INSERT INTO directus_relations (many_collection,many_field,one_collection)
                     VALUES ('character_models','identity','characters')""")
        for index, (key, label) in enumerate(FIELDS.items(), 1):
            hidden = key in ("form_revision", "collection_visible")
            fixed = hidden or key == "id"
            interface = "pazuani-item-identity" if key == "id" else "input"
            c.execute("""INSERT INTO directus_fields
                (collection,field,special,interface,readonly,hidden,sort,width,translations,required,note)
                VALUES ('character_models',%s,%s,%s,%s,%s,%s,'half',%s,%s,%s)""",
                      (key, None if key in COLUMNS else "alias,no-data", interface, fixed, hidden, index,
                       labels(label), not fixed and key not in ("grace_max", "costume_model_id"), NOTES.get(key)))
        scope = json.dumps({"_and": character_filters()})
        # Directus 12.8 basic read permissions cover whole collections.
        # Only non-player identity metadata lives on the hidden relationship.
        for _, policy in policies:
            c.execute("""INSERT INTO directus_permissions (policy,collection,action,fields,permissions)
                         VALUES (%s,'characters','read','*','{}')""", (policy,))
            for action in ("read", "update"):
                c.execute("""INSERT INTO directus_permissions (policy,collection,action,fields,permissions)
                    VALUES (%s,'character_models',%s,%s,%s)""", (policy, action, "*", "{}"))
        layout = {"tabular": {"fields": ["id", "identity.name", "model_id"], "sort": ["identity.collection_no"]}}
        c.execute("""INSERT INTO directus_presets (collection,layout,layout_query,filter)
            VALUES ('character_models','tabular',%s,%s)""", (json.dumps(layout), scope))
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool:
        configure(pool, apply=args.apply)
