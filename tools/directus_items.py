"""One-time Directus 12.8 metadata for the existing item_master table. No DDL."""
import json

COLLECTION = "item_master"
FIELDS = (
    ("item_id", "道具编号", "input", True),
    ("use_item_id", "使用类型", "pazuani-item-identity", True),
    ("name", "名称", "input", False),
    ("txt", "说明", "input-multiline", False),
    ("ctgry_id", "类别编号", "input", False),
    ("icon_id", "图标编号", "input", False),
)


def configure(cursor, policies):
    cursor.execute("SELECT module_bar FROM directus_settings WHERE id=1 FOR UPDATE")
    modules = json.loads(cursor.fetchone()[0] or "[]")
    modules = [dict(type="module", id="content", enabled=True)] + [
        m for m in modules if m.get("id") != "content"]
    cursor.execute("UPDATE directus_settings SET module_bar=%s WHERE id=1", (json.dumps(modules),))
    cursor.execute("""INSERT INTO directus_collections
        (collection,icon,display_template,translations,accountability,sort)
        VALUES (%s,'inventory_2','{{item_id}} · {{name}}',%s,'all',1)""",
        (COLLECTION, json.dumps([dict(language=lang, translation="道具资料")
                                for lang in ("zh-CN", "en-US")])))
    for index, (field, label, interface, readonly) in enumerate(FIELDS, 1):
        translations = [dict(language=lang, translation=label) for lang in ("zh-CN", "en-US")]
        options = {"maxLength": {"name":128, "txt":2048}[field]} if field in ("name","txt") else {}
        cursor.execute("""INSERT INTO directus_fields
            (collection,field,interface,readonly,sort,width,translations,options,required)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (COLLECTION, field, interface, readonly, index, "full" if field in ("name","txt") else "half",
             json.dumps(translations), json.dumps(options), field == "name"))
    # Directus 12.8 basic permissions apply to whole collections. The hook
    # enforces the four editable columns for every role, including admins.
    for policy in policies:
        for action in ("read", "update"):
            cursor.execute("""INSERT INTO directus_permissions (policy,collection,action,fields,permissions)
                              VALUES (%s,%s,%s,'*','{}')""", (policy, COLLECTION, action))
    layout = {"tabular": {"fields": [f[0] for f in FIELDS], "sort": ["item_id"]}}
    cursor.execute("""INSERT INTO directus_presets (collection,layout,layout_query)
                      VALUES (%s,'tabular',%s)""", (COLLECTION, json.dumps(layout)))
