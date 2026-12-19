"""Import reviewed FC2 book entries after the other research patches (test compatibility)."""

import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import tempfile

import character_definitions
import character_synthesis
from database import definitions
import puzzle_rules
import restore_characters as research


ROOT = Path(__file__).resolve().parents[1]
FC2 = ROOT / "backend/account/fc2.json"
STATS = {"cost": "cost", "maxLevel": "em_maxlv", "hp": "em_hpmini", "attack": "em_atmini",
         "recovery": "em_remini", "maxHp": "em_hpmax", "maxAttack": "em_atmax", "maxRecovery": "em_remax"}
LIMITS = {"銅たぬき": 4, "銀たぬき": 5, "金たぬき": 6, "黒たぬき": 7}


def reviewed(rows):
    numbers = Counter(row["number"] for row in rows)
    result = {}
    for row in rows:
        if "model" not in row:
            continue
        model, number = row["model"], row["number"]
        if (type(model) is not int or model <= 0 or model in result or type(number) is not int
                or number <= 0 or numbers[number] != 1 or row.get("ambiguous") or not row["name"].strip()):
            raise ValueError(f"unresolved FC2 identity: {number}")
        if ("stars" in row and (type(row["stars"]) is not int or row["stars"] not in range(1, 8))
                or "attribute" in row and row["attribute"] not in puzzle_rules.ATTRIBUTES
                or any(type(row[k]) is not int or row[k] < 1 for k in STATS if k in row)
                or any(k in row for k in row.get("disputed", []))):
            raise ValueError(f"invalid FC2 data: {number}")
        result[model] = row
    return result


def candidates(db):
    excluded = set()
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='resource_only_characters'").fetchone():
        excluded.update(r[0] for r in db.execute("SELECT id FROM resource_only_characters"))
    result = {}
    for key, model in db.execute("""
            SELECT c.id,c.model_id FROM characters c JOIN seed.characters s ON s.id=c.id
            JOIN character_parameters p ON p.id=c.id AND p.em_id=c.id AND p.model_id=c.model_id
                AND p.em_name=c.name AND p.star_id=c.star_id AND c.collection_no=p.book_no
            WHERE c.collection_visible=1 AND c.model_id IN
                (SELECT model_id FROM characters GROUP BY model_id HAVING count(*)=1)"""):
        if key not in excluded:
            result[model] = key
    return result


def ability(label, known):
    if label in known:
        return known[label]
    name, level = re.fullmatch(r"(.*?)(?:LV(\d+))?", label).groups()
    level = int(level) if level else None
    item = dict(name=name, level=level, description="")
    # FC2 能力一覧 gives the attacking color for each flag, not the wearer's color.
    if level in (1, 2, 3, 4) and name.endswith("の旗印") and name[0] in research.COLORS:
        target = dict(zip("炎氷嵐聖魔", "嵐炎氷魔聖"))[name[0]]
        item.update(rates={target: (100 - 5 * level) / 100},
                    description=f"{target}属性からの被ダメージを{5 * level}%軽減する。")
    if name.startswith("属性特攻・") and name[5:] in research.COLORS and level in (2, 3, 4):
        item["description"] = f"{name[5:]}属性の敵への自身の攻撃力を{level * 25}%上げる。"
    if re.fullmatch(r"[炎氷嵐聖魔]の(休息|召喚|円陣)", name):
        item["rates"] = {name[0]: None}  # Existing test-compatible estimate.
    index = research.skill_effect(item)["em_cnattypeid"] - 1
    if index >= 0 and not item["description"]:
        item["description"] = puzzle_rules.description(index)
    return item


def slots(row):
    """Keep the original slot positions. Unknown thresholds stay in the research UI."""
    skills = row.get("skills", [])
    if len(skills) > 4:
        raise ValueError("too many FC2 skill slots")
    previous = 0
    for i, label in enumerate(skills):
        if not label:
            continue
        if not i:
            yield i, label, 0
            continue
        match = re.fullmatch(r"(.+) \[\+(\d+)\]", label)
        if not match:
            continue
        threshold = int(match[2])
        if not previous < threshold <= 99:
            raise ValueError(f"invalid FC2 awakening threshold: {row['number']}")
        previous = threshold
        yield i, match[1], threshold


def install_skills(db, rows):
    famitsu = json.loads((ROOT / "frontend/src/characters/famitsu.json").read_text(encoding="utf-8"))
    known = {research.skill_name(r["skill"]): r["skill"] for r in famitsu.values() if r.get("skill")}
    records, _ = definitions.read_connection(db)
    existing = {s["name"]: s for s in records[2] if s["kind"] == "skill"}
    effects = {s["id"]: s["param"] for s in records[3]}
    needed = {label for row in rows for _, label, _ in slots(row)}
    additions = []
    ids = {}
    for label in sorted(needed | {""}):
        skill = ability(label, known)
        entry = existing.get(label)
        if entry is None:
            additions.append(skill)
            continue
        ids[label] = entry["id"]
        if skill["name"] in ("戦術の達人", "交渉の達人", "斥候の達人", "登用の達人"):
            effect = research.skill_effect(skill)
            if effects[entry["effect_id"]] != effect:
                research._write_effect(db, entry["effect_id"], effect)
    ids.update(research.add_skills(db, records, additions))
    return ids


def supplement(db, key, row, ids, specials):
    def params(prefix):
        cursor = db.execute(f"SELECT * FROM {prefix}.character_parameters WHERE id=?", (key,))
        return dict(zip((column[0] for column in cursor.description), cursor.fetchone()))

    old, seed = params("main"), params("seed")
    changes = {"em_name": row["name"]}
    if "stars" in row:
        changes["star_id"] = 0 if row["stars"] == 1 else row["stars"]
    if "attribute" in row:
        changes["em_attribute"] = puzzle_rules.ATTRIBUTES.index(row["attribute"])
    for field, column in STATS.items():
        if field in row and old[column] == seed[column]:
            changes[column] = row[field]
    # Never create a descending growth curve or guess a missing endpoint.
    for prefix in ("em_hp", "em_at", "em_re"):
        low, high = prefix + "mini", prefix + "max"
        if changes.get(low, old[low]) > changes.get(high, old[high]):
            changes.pop(low, None)
            changes.pop(high, None)
    if "em_hpmini" in changes and old["em_hpnow"] == seed["em_hpnow"]:
        changes["em_hpnow"] = changes["em_hpmini"]
    if ("special" in row and old["special_id"] == seed["special_id"]
            and not db.execute("SELECT 1 FROM character_special_overrides WHERE id=?", (key,)).fetchone()):
        changes["special_id"] = specials[row["special"]]
    for i, label, threshold in slots(row):
        field = f"skill_{i + 1}"
        if old[field] not in (seed[field], ids[""]):
            continue
        if i:
            unlock = f"awake_skill_{i}"
            if old[unlock]:
                continue
            changes[unlock] = threshold
        changes[field] = ids[label]
    changes = {k: v for k, v in changes.items() if old[k] != v}
    if not changes:
        return False
    db.execute("UPDATE characters SET name=?,star_id=? WHERE id=?",
               (row["name"], changes.get("star_id", old["star_id"]), key))
    columns = ",".join(f"{k}=?" for k in changes)
    db.execute(f"UPDATE character_parameters SET {columns} WHERE id=?", (*changes.values(), key))
    return True


def import_rows(db, rows):
    active = reviewed(rows)
    keys = candidates(db)
    if not active.keys() <= keys.keys():
        raise ValueError(f"unavailable FC2 models: {sorted(active.keys() - keys.keys())}")
    changed = research.assign_numbers(db, {m: r["number"] for m, r in active.items()}, keys)
    ids = install_skills(db, active.values())
    specials = {name: key for key, name, geo in db.execute("""
        SELECT s.id,s.name,e.em_geo FROM specials s JOIN special_effects e ON e.id=s.effect_id""")
                if 1 <= geo <= len(puzzle_rules.SPECIALS) and puzzle_rules.SPECIALS[geo - 1][1] == name}
    materials = []
    for model, row in active.items():
        key = keys[model]
        if supplement(db, key, row, ids, specials):
            changed.add(model)
        if "awakeningLimit" in row:
            if LIMITS.get(row["name"]) != row["awakeningLimit"]:
                raise ValueError("invalid FC2 awakening material")
            materials.append(dict(chara_id=key, rarity=row["awakeningLimit"]))
    rules = character_synthesis.load_rules(db)
    if {m["rarity"] for m in materials} != set(LIMITS.values()) or len(materials) != len(LIMITS):
        raise ValueError("incomplete FC2 awakening materials")
    materials.sort(key=lambda r: r["rarity"])
    if rules["awakening_materials"] != materials:
        rules["awakening_materials"] = materials
        definitions.write_rules(db, "character_synthesis_rules", rules)
    character_synthesis.load_rules(db)
    updated, indexes = definitions.read_connection(db)
    character_definitions.parse(*updated, indexes=indexes)
    return sorted(changed)


def restore(path, *, commit=False):
    path = Path(path).resolve(strict=True)
    if path.samefile(definitions.DEFAULT_PATH):
        raise ValueError("cannot change the bootstrap database")
    rows = json.loads(FC2.read_text(encoding="utf-8"))
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        if definitions._validated_version(db, path) != definitions.SCHEMA_VERSION:
            raise ValueError("FC2 requires a v7 definition database")
        db.execute("ATTACH DATABASE ? AS seed", (definitions.DEFAULT_PATH.as_uri() + "?mode=ro",))
        db.execute("BEGIN IMMEDIATE")
        result = import_rows(db, rows)
        if commit:
            db.commit()
        else:
            db.rollback()
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=ROOT / "runtime")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    database = args.runtime / "definitions.sqlite"
    if args.apply:
        with tempfile.NamedTemporaryFile(dir=args.runtime, prefix="definitions.fc2.", suffix=".bak",
                                         delete=False) as backup:
            print("Backup", backup.name)
        with closing(sqlite3.connect(database.resolve(strict=True).as_uri() + "?mode=ro", uri=True)) as db:
            with closing(sqlite3.connect(backup.name)) as output:
                db.backup(output)
    changed = restore(database, commit=args.apply)
    print("Applied" if args.apply else "Preview", len(changed), "models")
