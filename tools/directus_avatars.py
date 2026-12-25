"""Install native Directus cards or synchronize their derived avatar files."""
import argparse
from datetime import datetime, timezone
from contextlib import closing
import json
from pathlib import Path
import re
import shutil
import tempfile

from database.mysql_store import Pool
from tools.render_avatars import FOLDER, PREFIX, file_id, render, sha

LABEL = "武将小头像"
CARDS = dict(imageSource="avatar", imageFit="contain", title="{{name}}",
             subtitle="图鉴 {{collection_no}} · 模型 {{model_id}}")
EXPRESSION = f"concat('{PREFIX}',lpad(model_id,12,'0'))"


def verified(cache, models):
    data = json.loads((cache / "avatars.json").read_bytes())
    if not models or not {file_id(m) for m in models} <= data.keys():
        raise ValueError("incomplete avatar directory")
    files = {}
    for uid, entry in data.items():
        if uid != file_id(entry["model"]) or not re.fullmatch("[0-9a-f]{64}", entry["digest"]):
            raise ValueError("invalid avatar manifest")
        name = uid + "-" + entry["digest"] + ".png"
        blob = (cache / name).read_bytes()
        if sha(blob) != entry["digest"] or len(blob) != entry["size"]:
            raise ValueError("avatar content mismatch")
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


def column(c):
    c.execute("""SELECT generation_expression,extra FROM information_schema.columns
        WHERE table_schema=DATABASE() AND table_name='characters' AND column_name='avatar'""")
    row = c.fetchone()
    if not row:
        return False
    if PREFIX not in row[0] or 'model_id' not in row[0] or 'VIRTUAL GENERATED' not in row[1] or 'INVISIBLE' not in row[1]:
        raise ValueError("unexpected avatar column")
    return True


def install_cards(c, policies):
    c.execute("""INSERT INTO directus_fields
        (collection,field,special,interface,display,readonly,hidden,sort,width,translations)
        VALUES ('characters','avatar','file','file-image','image',1,0,99,'half',%s)""",
              (json.dumps([dict(language=k, translation="小头像") for k in ("zh-CN","en-US")]),))
    c.execute("""INSERT INTO directus_relations (many_collection,many_field,one_collection)
                 VALUES ('characters','avatar','directus_files')""")
    # Basic Directus permissions are collection-wide. This library is reserved for game assets.
    for policy in policies:
        c.execute("""INSERT INTO directus_permissions (policy,collection,action,fields,permissions)
                     VALUES (%s,'directus_files','read','*','{}')""", (policy,))
    c.execute("""SELECT id,layout_options,layout_query FROM directus_presets
        WHERE collection='characters' AND (layout IN ('pazuani-gallery','cards') OR (layout='tabular' AND bookmark IS NULL AND user IS NULL AND role IS NULL)) FOR UPDATE""")
    for key, options, query in c.fetchall():
        options = json.loads(options or "{}")
        query = json.loads(query or "{}")
        options.setdefault("cards", {}).update(CARDS)
        query.setdefault("cards", {}).setdefault("sort", ["collection_no"])
        c.execute("""UPDATE directus_presets SET layout='cards',layout_options=%s,layout_query=%s
                     WHERE id=%s""", (json.dumps(options), json.dumps(query), key))


def configure(pool, cache, uploads, *, apply=False, sync=False):
    with pool.lease() as db, db.cursor() as c:
        c.execute("SELECT DISTINCT model_id FROM characters")
        models = {m for m, in c}
        exists = column(c)
        c.execute("SELECT name FROM directus_folders WHERE id=%s", (FOLDER,))
        folder = c.fetchone()
        if folder and folder != (LABEL,):
            raise ValueError("avatar folder collision")
        c.execute("""SELECT p.id FROM directus_roles r JOIN directus_access a ON a.role=r.id
            JOIN directus_policies p ON p.id=a.policy WHERE p.app_access=1 AND p.admin_access=0
            AND p.name=r.name AND r.name IN ('资料编辑','游戏管理员')
            AND (SELECT COUNT(*) FROM directus_access b WHERE b.policy=p.id)=1""")
        policies = [row[0] for row in c]
        if len(set(policies)) != 2 or len(policies) != 2:
            raise ValueError("expected dedicated game roles")
        c.execute("SELECT COUNT(*) FROM directus_fields WHERE collection='characters' AND field='avatar'")
        registered = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM directus_files WHERE folder IS NULL OR folder<>%s", (FOLDER,))
        if c.fetchone()[0]:
            raise ValueError("file library contains unrelated files")
        if sync:
            if not (registered == 1 and exists and folder):
                raise ValueError("cards are not installed")
        else:
            c.execute("""SELECT COUNT(*) FROM directus_permissions WHERE policy IN (%s,%s)
                AND collection IN ('directus_files','directus_folders') AND action='read'""", policies)
            if registered or c.fetchone()[0]:
                raise ValueError("existing field or file policies")
            c.execute("""SELECT COUNT(*) FROM directus_presets WHERE collection='characters'
                         AND bookmark IS NULL AND user IS NULL AND role IS NULL AND layout IN ('cards','pazuani-gallery','tabular')""")
            if c.fetchone()[0] != 1:
                raise ValueError("missing global character preset")
    files = verified(cache, models)
    print("Models", len(models), "files", len(files), flush=True)
    if not apply:
        return
    publish_files(cache, uploads, files)
    with pool.lease() as db, db.cursor() as c:
        if not exists:
            # Invisible preserves explicit game projections, seed imports and SELECT * backups.
            c.execute("""SELECT character_set_name,collation_name FROM information_schema.columns
                         WHERE table_schema=DATABASE() AND table_name='directus_files' AND column_name='id'""")
            charset, collation = c.fetchone()
            if not all(re.fullmatch('[a-z0-9_]+', v) for v in (charset, collation)):
                raise ValueError("invalid file ID encoding")
            c.execute(f"""ALTER TABLE characters ADD COLUMN avatar CHAR(36)
                CHARACTER SET {charset} COLLATE {collation} GENERATED ALWAYS AS ({EXPRESSION}) VIRTUAL INVISIBLE""")
            if not column(c):
                raise ValueError("missing generated column")
        if not folder:
            c.execute("INSERT INTO directus_folders (id,name) VALUES (%s,%s)", (FOLDER, LABEL))
        c.execute("""SELECT id,folder,filename_disk,storage FROM directus_files
                     WHERE id LIKE %s FOR UPDATE""", (PREFIX+"%",))
        existing = {}
        for uid, owner, disk, storage in c:
            if owner != FOLDER or storage != "local":
                raise ValueError("unrelated Directus file in avatar namespace")
            existing[uid] = disk
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        changed = [(uid, "local", name, f"model-{a['model']}.png", f"模型 {a['model']} 小头像", "image/png", FOLDER,
                    a["size"], a["width"], a["height"], now)
                   for uid, (name, a) in files.items() if existing.get(uid) != name]
        if changed:
            c.executemany("""INSERT INTO directus_files
                (id,storage,filename_disk,filename_download,title,type,folder,filesize,width,height,uploaded_on)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON DUPLICATE KEY UPDATE filename_disk=VALUES(filename_disk),filesize=VALUES(filesize),
                width=VALUES(width),height=VALUES(height),modified_on=GREATEST(CURRENT_TIMESTAMP,modified_on+INTERVAL 1 SECOND)""",
                          changed)
        if not sync:
            install_cards(c, policies)
        c.execute("""SELECT COUNT(*) FROM characters c LEFT JOIN directus_files f ON f.id=c.avatar
                     WHERE f.id IS NULL OR f.folder<>%s OR f.type<>'image/png'""", (FOLDER,))
        if c.fetchone()[0]:
            raise ValueError("missing linked avatars")
        db.commit()
        print("Updated files", len(changed))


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
