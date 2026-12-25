"""Provision native character images, or synchronize derived PNGs without DDL."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import tempfile

from database.mysql_store import Pool
from game.character_collection import COSTUME_OFFSET
from tools.render_avatars import FOLDER, PREFIX, PORTRAIT_PREFIX, file_id, render, sha

ART = {
    "avatar": (PREFIX, FOLDER, "小头像"),
    "portrait": (PORTRAIT_PREFIX, "af30a71d-1973-41d1-8c0a-039c22bb9cd1", "立绘"),
}
FIELDS = ("avatar", "portrait", "costume_avatar", "costume_portrait")
CARDS = dict(imageSource="avatar", imageFit="contain", title="{{name}}",
             subtitle="图鉴 {{collection_no}} · 模型 {{model_id}}")


def verified(cache, models, kind):
    data = json.loads((cache / (kind + "s.json")).read_bytes())
    if not models or {file_id(m, kind) for m in models} != data.keys():
        raise ValueError("incomplete or stale " + kind + " directory")
    files = {}
    for uid, entry in data.items():
        if uid != file_id(entry["model"], kind) or not re.fullmatch("[0-9a-f]{64}", entry["digest"]):
            raise ValueError("invalid image manifest")
        name = uid + "-" + entry["digest"] + ".png"
        blob = (cache / name).read_bytes()
        if sha(blob) != entry["digest"] or len(blob) != entry["size"]:
            raise ValueError("image content mismatch")
        files[uid] = (name, entry)
    return files


def publish_files(cache, uploads, files):
    for name, entry in files.values():
        target = uploads / name
        if target.is_file() and sha(target.read_bytes()) == entry["digest"]:
            continue
        with tempfile.NamedTemporaryFile(dir=uploads, delete=False) as temp:
            with (cache / name).open("rb") as source:
                shutil.copyfileobj(source, temp)
        path = Path(temp.name)
        try:
            if sha(path.read_bytes()) != entry["digest"]:
                raise ValueError("staged PNG changed")
            path.chmod(0o644)
            path.replace(target)
        finally:
            path.unlink(missing_ok=True)


def expressions(models):
    # Same pairing as game.admin.atlas.publish. Only verified pairs get links.
    pairs = sorted(m for m in models if m < COSTUME_OFFSET and m + COSTUME_OFFSET in models)
    condition = "model_id IN (" + ",".join(map(str, pairs)) + ")" if pairs else "FALSE"
    result = {}
    for kind, (prefix, _, _) in ART.items():
        result[kind] = f"concat('{prefix}',lpad(model_id,12,'0'))"
        result["costume_" + kind] = (
            f"IF({condition},concat('{prefix}',lpad(model_id+{COSTUME_OFFSET},12,'0')),NULL)")
    return result


def provision_columns(c, expressions, columns):
    c.execute("""SELECT character_set_name,collation_name FROM information_schema.columns
                 WHERE table_schema=DATABASE() AND table_name='directus_files' AND column_name='id'""")
    charset, collation = c.fetchone()
    if not all(re.fullmatch('[a-z0-9_]+', v) for v in (charset, collation)):
        raise ValueError("invalid file ID encoding")
    # INVISIBLE keeps positional game imports and SELECT * backups unchanged.
    clauses = []
    for field in FIELDS:
        if field not in columns or field.startswith("costume_"):
            action = "MODIFY" if field in columns else "ADD"
            clauses.append(f"{action} COLUMN {field} CHAR(36) CHARACTER SET {charset} COLLATE {collation} "
                           f"GENERATED ALWAYS AS ({expressions[field]}) VIRTUAL INVISIBLE")
    if clauses:
        c.execute("ALTER TABLE characters " + ", ".join(clauses))


# Directus 12.8 applies luminosity blending to disabled file-image controls.
# Target only these previews, leaving the native readonly behavior intact.
IMAGE_CSS = (
    '[data-collection="characters"]:is('
    + ", ".join(f'[data-field="{field}"]' for field in FIELDS)
    + ') .image-preview.disabled:not(.non-editable) img { mix-blend-mode: normal; }'
)


def image_labels(field):
    label = ("觉醒" if field.startswith("costume_") else "") + ART[field.split("_")[-1]][2]
    return json.dumps([dict(language=k, translation=label) for k in ("zh-CN", "en-US")])


def install_image_display(c):
    # The paired artwork is labeled 觉醒 by project decision. The client protocol
    # retains its independent awake_model_id and costume_change_id fields.
    c.execute("""UPDATE directus_fields SET hidden=1
                 WHERE collection='characters' AND field='awake_model_id' AND readonly=1""")
    for field in ("costume_avatar", "costume_portrait"):
        c.execute("""UPDATE directus_fields SET translations=%s
                     WHERE collection='characters' AND field=%s AND readonly=1 AND interface='file-image'""",
                  (image_labels(field), field))
    c.execute("SELECT id,custom_css FROM directus_settings FOR UPDATE")
    settings = c.fetchall()
    if len(settings) != 1:
        raise ValueError("expected a single Directus project")
    key, css = settings[0]
    if IMAGE_CSS not in (css or ""):
        c.execute("UPDATE directus_settings SET custom_css=%s WHERE id=%s",
                  ((css + "\n" if css else "") + IMAGE_CSS, key))


def install_cards(c, policies, registered):
    if not registered:
        for policy in policies:
            c.execute("""INSERT INTO directus_permissions (policy,collection,action,fields,permissions)
                         VALUES (%s,'directus_files','read','*','{}')""", (policy,))
    # Put the image pairs side by side before the numerical fields.
    if registered != set(FIELDS):
        c.execute("""UPDATE directus_fields SET sort=sort+4
                     WHERE collection='characters' AND field<>'avatar'""")
    for index, field in enumerate(FIELDS, 1):
        if field in registered:
            c.execute("UPDATE directus_fields SET sort=%s WHERE collection='characters' AND field=%s",
                      (index, field))
            continue
        c.execute("""INSERT INTO directus_fields
            (collection,field,special,interface,display,readonly,hidden,sort,width,translations)
            VALUES ('characters',%s,'file','file-image','image',1,0,%s,'half',%s)""",
                  (field, index, image_labels(field)))
        c.execute("""INSERT INTO directus_relations (many_collection,many_field,one_collection)
                     VALUES ('characters',%s,'directus_files')""", (field,))
    install_image_display(c)
    c.execute("""UPDATE directus_fields SET options=%s
                 WHERE collection='characters' AND field IN ('avatar','portrait','costume_avatar','costume_portrait')""",
              (json.dumps(dict(crop=False, enableCreate=False, enableSelect=False)),))
    c.execute("""SELECT id,layout_options,layout_query,filter FROM directus_presets
                 WHERE collection='characters' AND bookmark IS NULL FOR UPDATE""")
    scope = [{key: {"_lt": COSTUME_OFFSET}} for key in ("id", "model_id")]
    for key, options, query, filters in c.fetchall():
        options = json.loads(options or "{}")
        query = json.loads(query or "{}")
        filters = json.loads(filters or "{}")
        parts = filters["_and"] if set(filters) == {"_and"} else [filters] if filters else []
        parts.extend(rule for rule in scope if rule not in parts)
        options.setdefault("cards", {}).update(CARDS)
        query.setdefault("cards", {}).setdefault("sort", ["collection_no"])
        query["cards"]["page"] = 1
        c.execute("""UPDATE directus_presets SET layout='cards',layout_options=%s,layout_query=%s,filter=%s
                     WHERE id=%s""", (json.dumps(options), json.dumps(query), json.dumps({"_and": parts}), key))


def preflight(c, sync):
    c.execute("SELECT DISTINCT model_id FROM characters")
    models = {m for m, in c}
    for m in models:
        file_id(m)
    c.execute("""SELECT column_name,generation_expression,extra FROM information_schema.columns
        WHERE table_schema=DATABASE() AND table_name='characters'
        AND column_name IN ('avatar','portrait','costume_avatar','costume_portrait')""")
    columns = set()
    for field, expr, extra in c:
        if (ART[field.split("_")[-1]][0] not in expr or 'model_id' not in expr
                or 'VIRTUAL GENERATED' not in extra or 'INVISIBLE' not in extra):
            raise ValueError("unexpected character column " + field)
        columns.add(field)
    c.execute("""SELECT field FROM directus_fields WHERE collection='characters'
                 AND field IN ('avatar','portrait','costume_avatar','costume_portrait')""")
    registered = {field for field, in c}
    if registered not in (set(), {"avatar"}, set(FIELDS)) or not registered <= columns:
        raise ValueError("unexpected image field configuration")
    if sync and registered != set(FIELDS):
        raise ValueError("install image fields before synchronization")
    c.execute("""SELECT p.id FROM directus_roles r JOIN directus_access a ON a.role=r.id
        JOIN directus_policies p ON p.id=a.policy WHERE p.app_access=1 AND p.admin_access=0
        AND p.name=r.name AND r.name IN ('资料编辑','游戏管理员')
        AND (SELECT COUNT(*) FROM directus_access b WHERE b.policy=p.id)=1""")
    policies = [row[0] for row in c]
    if len(set(policies)) != 2 or len(policies) != 2:
        raise ValueError("expected dedicated game roles")
    c.execute("""SELECT policy,action FROM directus_permissions WHERE policy IN (%s,%s)
                 AND collection='directus_files'""", policies)
    if sorted(c.fetchall()) != (sorted((p, "read") for p in policies) if registered else []):
        raise ValueError("unexpected file permissions")
    c.execute("""SELECT COUNT(*) FROM directus_presets WHERE collection='characters'
                 AND bookmark IS NULL AND user IS NULL AND role IS NULL""")
    if c.fetchone()[0] != 1:
        raise ValueError("missing global character preset")
    c.execute("SELECT COUNT(*) FROM directus_files WHERE folder IS NULL OR folder NOT IN (%s,%s)",
              tuple(v[1] for v in ART.values()))
    if c.fetchone()[0]:
        raise ValueError("file library contains unrelated files")
    return models, columns, registered, policies


def update_files(c, kind, files):
    prefix, folder, label = ART[kind]
    c.execute("SELECT name FROM directus_folders WHERE id=%s", (folder,))
    row = c.fetchone()
    if not row:
        c.execute("INSERT INTO directus_folders (id,name) VALUES (%s,%s)", (folder, "武将"+label))
    elif row != ("武将"+label,):
        raise ValueError("image folder collision")
    c.execute("""SELECT id,folder,filename_disk,storage FROM directus_files
                 WHERE id LIKE %s FOR UPDATE""", (prefix+"%",))
    existing = {}
    for uid, owner, disk, storage in c:
        if owner != folder or storage != "local":
            raise ValueError("unrelated Directus file in image namespace")
        existing[uid] = disk
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    changed = [(uid, "local", name, f"{kind}-{a['model']}.png", f"模型 {a['model']} {label}",
                "image/png", folder, a["size"], a["width"], a["height"], now)
               for uid, (name, a) in files.items() if existing.get(uid) != name]
    if changed:
        c.executemany("""INSERT INTO directus_files
            (id,storage,filename_disk,filename_download,title,type,folder,filesize,width,height,uploaded_on)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON DUPLICATE KEY UPDATE filename_disk=VALUES(filename_disk),filesize=VALUES(filesize),
            width=VALUES(width),height=VALUES(height),modified_on=GREATEST(CURRENT_TIMESTAMP,modified_on+INTERVAL 1 SECOND)""",
                      changed)
    print(kind, "updated files", len(changed), flush=True)


def configure(pool, cache, uploads, *, apply=False, sync=False):
    with pool.lease() as db, db.cursor() as c:
        models, columns, registered, policies = preflight(c, sync)
    files = {kind: verified(cache, models, kind) for kind in ART}
    print("Verified model pairs", len(models), flush=True)
    if not apply:
        return
    for batch in files.values():
        publish_files(cache, uploads, batch)
    with pool.lease() as db, db.cursor() as c:
        if not sync:
            provision_columns(c, expressions(models), columns)
            install_cards(c, policies, registered)
        for kind, batch in files.items():
            update_files(c, kind, batch)
        c.execute("SELECT model_id,avatar,portrait,costume_avatar,costume_portrait FROM characters")
        for m, *links in c:
            pair = m + COSTUME_OFFSET
            expected = [file_id(m, k) for k in ART]
            expected.extend(file_id(pair, k) if m < COSTUME_OFFSET and pair in models else None for k in ART)
            if links != expected:
                raise ValueError("image mapping changed, rerun provisioning for model " + str(m))
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for opt in ("runtime", "cache", "uploads"):
        parser.add_argument("--"+opt, type=Path, required=True)
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--sync", action="store_true")
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool:
        if args.assets:
            render(pool, args.assets, args.cache)
        configure(pool, args.cache, args.uploads, apply=args.apply, sync=args.sync)
