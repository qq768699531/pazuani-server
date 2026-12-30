"""Load the reviewed character catalog into a fresh emulator test database."""
from pathlib import Path
import re

from database import definitions
from database.core import connect
from game import character_collection, character_definitions, grace
from tools import restore_characters
from tests.mysql_instance import instance
from tools import complete_characters, restore_character_reference, restore_fc2, restore_posters


# 模拟服须在加载目录、建档和生成场次前完成 prepare，避免旧场次复用过期模型。
# 只读导出 SELECT c.id,c.collection_no,m.model_id,HEX(c.name),c.star_id,m.awake_model_id,m.costume_model_id
# FROM characters c JOIN character_models m USING(id) ORDER BY c.id。与普通种子测试分开。
def _snapshot(path):
    # TSV: c.id, c.collection_no, m.model_id, HEX(c.name), c.star_id,
    # m.awake_model_id, m.costume_model_id. A SQL NULL is the text NULL.
    identities, models = {}, {}
    with Path(path).open(encoding="utf-8-sig") as stream:
        for line in stream:
            key, number, model, encoded, star, awake, costume = line.rstrip("\r\n").split("\t")
            key = int(key)
            name = bytes.fromhex(encoded).decode("utf-8")
            if key in identities or not name.strip():
                raise ValueError(f"duplicate character or empty name for {key}")
            identities[key] = name, int(star), int(number)
            models[key] = int(model), int(awake), None if costume == "NULL" else int(costume)
    if not identities:
        raise ValueError("empty character snapshot")
    # GlobalWork.IsFox checks character IDs. A snapshot can match the source
    # exactly and still disable Grace Road if these point to ordinary models.
    for key, model in zip(grace.FOX_IDS, (8529, 8530, 8531), strict=True):
        if key in models and models[key][0] != model:
            raise ValueError(f"fox {key} requires model {model}, got {models[key][0]}")
    return identities, models


def _read(conn, expected):
    identities = {key: (name, star, number) for key, name, star, number in conn.execute(
        "SELECT id,name,star_id,collection_no FROM characters FOR UPDATE")}
    models = {key: (model, awake, costume) for key, model, awake, costume in conn.execute(
        "SELECT id,model_id,awake_model_id,costume_model_id FROM character_models FOR UPDATE")}
    for table, rows in (("characters", identities), ("character_models", models)):
        if rows.keys() != expected.keys():
            extra = rows.keys() - expected.keys()
            missing = expected.keys() - rows.keys()
            raise ValueError(f"{table} local_only={len(extra)} {sorted(extra)[:10]} "
                             f"snapshot_only={len(missing)} {sorted(missing)[:10]}")
    return identities, models


def _artwork(models):
    return {key for key, (model, _, _) in models.items()
            if character_collection.is_artwork_only(key, {"model_id": model})}


def prepare(db, path):
    """Run before loading the game catalog, while the isolated server is stopped."""
    if not instance.cache_info().currsize or not any(
        db.mysql is pool and Path(db.runtime).resolve() == root
        for root, pool in instance().slots
    ):
        raise ValueError("expected this process's isolated test_db, not the seed or a configured server")

    identities, models = _snapshot(path)
    with connect(db) as conn:
        _, original = _read(conn, identities)
        if _artwork(original) != _artwork(models):
            raise ValueError("snapshot would change resource-only visibility")
    # Same ordering as tests.test_character_reference's full import.
    restore_characters.restore(db, commit=True)
    restore_characters.restore(db, artwork=True, commit=True)
    for module in (restore_posters, complete_characters, restore_fc2, restore_character_reference):
        module.restore(db, commit=True)

    with connect(db) as conn, conn:
        local, current = _read(conn, identities)
        renumber = [(k,) for k in local if local[k][2] != identities[k][2]]
        changed = [(*row, k) for k, row in identities.items() if local[k] != row]
        changed_models = [(*row, k) for k, row in models.items() if current[k] != row]
        # Vacate unique numbers before swapping them, as in restore_characters.assign_numbers.
        if renumber:
            conn.executemany("UPDATE characters SET collection_no=-id-1 WHERE id=%s", renumber)
        if changed:
            conn.executemany("UPDATE characters SET name=%s,star_id=%s,collection_no=%s WHERE id=%s", changed)
        if changed_models:
            conn.executemany("UPDATE character_models SET model_id=%s,awake_model_id=%s,costume_model_id=%s "
                             "WHERE id=%s", changed_models)
        if _read(conn, identities) != (identities, models):
            raise ValueError("character identity or model drift after synchronization")
        records, indexes = definitions.read_connection(conn)
        catalog = character_definitions.parse(*records, indexes=indexes)
        if {k for k, row in catalog.items() if not character_collection.is_public(k, row)} != _artwork(original):
            raise ValueError("resource-only visibility changed")
    return dict(snapshot=len(identities), identities_updated=len(changed), models_updated=len(changed_models),
                number_mismatch=len(renumber), name_mismatch=sum(local[k][0] != identities[k][0] for k in local),
                model_mismatch=sum(current[k][0] != models[k][0] for k in current),
                resource_only=len(_artwork(original)), drift=0,
                placeholders=sum(bool(re.fullmatch(r"Character [0-9]+", row[0])) for row in identities.values()))
