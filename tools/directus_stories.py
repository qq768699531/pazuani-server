"""Register ordinary story forms and enable the character gallery without DDL."""
import argparse
from contextlib import closing
import json
from pathlib import Path

from database.mysql_store import Pool, TABLES
from game import story_progress


def field(key, label, kind="integer", readonly=False):
    return dict(field=key, name=label, type=kind, meta=dict(
        interface="input-multiline" if kind == "text" else "input", readonly=readonly,
        width="full" if kind == "text" else "half", required=key not in ("label", "style")))


COLUMNS = ("part_id", "position", "payload")
ACTORS = dict(template="{{name}} · 模型 {{model_id}} · 星级 {{star_id}}", fields=[
    field("role_id", "角色 ID", readonly=True), field("name", "角色名称", "string", True),
    field("model_id", "模型 ID"), field("star_id", "星级")])
LINES = dict(template="{{frame}} · {{speaker}} · {{text}}", fields=[
    field("frame", "帧"), field("speaker", "说话人 ID"), field("label", "显示名", "string"),
    field("style", "样式"), field("text", "对白", "text")])
FIELDS = {
    "part_id": ("篇章 ID", "pazuani-item-identity", {}, None),
    "event": ("事件 ID", "input", {}, None),
    "payload": ("篇章名称", "input", {"maxLength": 100}, None),
    "requires": ("前置条件", "input", {}, "每组依次为篇章 ID 和事件类型，只读。"),
    "frames": ("总帧数", "input", {}, None),
    "actors": ("出场角色", "list", ACTORS, "仅可修改已有角色的模型和星级，将影响所有引用该角色的剧情。"),
    "lines": ("对白", "list", LINES, "按帧播放，帧号不可重复。旁白的说话人 ID 为 -1。"),
    "layers": ("时间轴与图层", "input-multiline", {"font": "monospace"}, "JSON 格式，须保留一个对白窗口。"),
    "position": ("篇章顺序", "input", {}, None),
    "form_revision": ("编辑版本", "input", {}, None),
}


def configure(pool, *, apply=False):
    with pool.lease() as db, db.cursor() as c:
        c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()")
        if {name for name, in c if not name.startswith("directus_")} != TABLES:
            raise ValueError("unexpected game tables")
        c.execute("SELECT * FROM story_schedule LIMIT 0")
        if {f[0] for f in c.description} != set(COLUMNS):
            raise ValueError("unexpected story_schedule columns")
        for table in ("directus_collections", "directus_fields", "directus_permissions", "directus_presets"):
            c.execute(f"SELECT COUNT(*) FROM {table} WHERE collection='story_schedule'")
            if c.fetchone()[0]:
                raise ValueError("existing story configuration in " + table)
        c.execute("""SELECT r.name,p.id FROM directus_roles r JOIN directus_access a ON a.role=r.id
            JOIN directus_policies p ON p.id=a.policy WHERE p.app_access=1 AND p.admin_access=0
            AND p.name=r.name AND (SELECT COUNT(*) FROM directus_access b WHERE b.policy=p.id)=1""")
        policies = [(name, policy) for name, policy in c if name in ("资料编辑", "游戏管理员")]
        if len(policies) != 2 or len(dict(policies)) != 2:
            raise ValueError("expected two dedicated editor policies")
        c.execute("SELECT part_id,payload FROM story_schedule ORDER BY position")
        events = []
        for part, payload in c:
            row = json.loads(payload)
            ids = [row[k] for k in story_progress.EVENTS if row[k]]
            if len(ids) != 1 or row["advPartId"] != part:
                raise ValueError("expected a single event per part")
            events.extend(ids)
        if sorted(events) != sorted(story_progress.STORY_IDS):
            raise ValueError("review schedule before enabling story forms")
        c.execute("SELECT revision,JSON_EXTRACT(payload,'$.revision') FROM story_edits WHERE id=1")
        revision, saved = c.fetchone()
        if revision != int(saved):
            raise ValueError("inconsistent story revision")
        print("Story events", len(events), "revision", revision)
        if not apply:
            return

        def labels(text):
            return json.dumps([dict(language=lang, translation=text) for lang in ("zh-CN", "en-US")])

        c.execute("""INSERT INTO directus_collections
            (collection,icon,display_template,translations,accountability,sort)
            VALUES ('story_schedule','menu_book','{{part_id}} · {{payload}}',%s,NULL,8)""", (labels("剧情资料"),))
        for index, (key, (label, interface, options, note)) in enumerate(FIELDS.items(), 1):
            fixed = key in ("part_id", "event", "requires", "position", "form_revision")
            c.execute("""INSERT INTO directus_fields
                (collection,field,special,interface,readonly,hidden,sort,width,translations,required,options,note)
                VALUES ('story_schedule',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                      (key, None if key in COLUMNS else "alias,no-data", interface, fixed,
                       key in ("position","form_revision"), index, "half" if key in ("part_id","event") else "full",
                       labels(label), key in ("frames","payload","layers"), json.dumps(options), note))
        for _, policy in policies:
            for action in ("read", "update"):
                c.execute("""INSERT INTO directus_permissions (policy,collection,action,fields,permissions)
                    VALUES (%s,'story_schedule',%s,'*','{}')""", (policy, action))
        layout = {"tabular": {"fields": ["part_id", "payload"], "sort": ["position"]}}
        c.execute("""INSERT INTO directus_presets (collection,layout,layout_query)
            VALUES ('story_schedule','tabular',%s)""", (json.dumps(layout),))
        c.execute("""UPDATE directus_presets SET layout='pazuani-gallery'
            WHERE collection='characters' AND bookmark IS NULL AND layout='tabular'""")
        print("Gallery presets", c.rowcount)
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool:
        configure(pool, apply=args.apply)
