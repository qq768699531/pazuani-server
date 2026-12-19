"""Optional v7 definition extensions. Existing character rows remain intact."""
from contextlib import closing
import hashlib
import json
import sqlite3

from database import definitions

SQL = definitions._SQL


def _read(db):
    tables = {r[0] for r in db.execute(SQL["atlas_tables"])}
    monsters, archived = [], []
    if "monster_definitions" in tables:
        cursor = db.execute(SQL["atlas_monsters"])
        keys = [c[0] for c in cursor.description]
        for values in cursor:
            row = dict(zip(keys, values))
            row["enabled"] = bool(row["enabled"])
            monsters.append(row)
    if "resource_only_characters" in tables:
        archived = [r[0] for r in db.execute(SQL["atlas_resources"])]
    revision = hashlib.sha256(json.dumps([monsters, archived]).encode()).hexdigest()
    return dict(monsters=monsters, archived=archived, revision=revision)


def load(path):
    with closing(definitions._connect_readonly(path)) as db:
        db.execute(SQL["begin_read"])
        return _read(db)


def save(path, operation, item, expected):
    with closing(sqlite3.connect(definitions._uri(path, "rw"), uri=True)) as db, db:
        db.execute(SQL["atlas_begin_write"])
        current = _read(db)
        if current["revision"] != expected:
            raise ValueError("图鉴配置已变化，请重新读取")
        db.execute(SQL["atlas_create_monsters"])
        db.execute(SQL["atlas_create_resources"])
        identifier = item["id"]
        if operation in ("create", "update", "delete"):
            exists = any(row["id"] == identifier for row in current["monsters"])
            if exists != (operation != "create"):
                raise ValueError("妖魔编号重复或记录不存在")
            if operation == "delete":
                db.execute(SQL["atlas_delete_monster"], (identifier,))
            else:
                if not db.execute(SQL["atlas_model"], (item["template_id"],)).fetchone():
                    raise ValueError("技能来源不存在")
                db.execute(SQL["atlas_save_monster"], item)
        elif operation in ("archive", "restore"):
            if db.execute(SQL["atlas_model"], (identifier,)).fetchone() != (item["model_id"],):
                raise ValueError("武将模型已变化")
            if (identifier in current["archived"]) != (operation == "restore"):
                raise ValueError("资源分类已变化")
            db.execute(SQL["atlas_" + operation], (identifier,))
        else:
            raise ValueError("未知图鉴操作")
        return _read(db)
