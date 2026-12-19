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
import character_growth
import character_synthesis
from database import definitions
import puzzle_rules
import restore_characters as research
import skill_research
from tools import portrait_matches
from tools.poster_panels import no_special
from tools.restore_posters import fill_poster_descriptions


ROOT = Path(__file__).resolve().parents[1]
FC2 = ROOT / "backend/account/fc2.json"
STATS = {"cost": "cost", "maxLevel": "em_maxlv", "hp": "em_hpmini", "attack": "em_atmini",
         "recovery": "em_remini", "maxHp": "em_hpmax", "maxAttack": "em_atmax", "maxRecovery": "em_remax"}
LIMITS = {"銅たぬき": 4, "銀たぬき": 5, "金たぬき": 6, "黒たぬき": 7}


def reviewed(rows):
    numbers = Counter(row["number"] for row in rows if not row.get("ambiguous"))
    result = {}
    for row in rows:
        if "model" not in row:
            continue
        model, number = row["model"], row["number"]
        if (type(model) is not int or model <= 0 or model in result or type(number) is not int
                or number <= 0 or numbers[number] != 1 or row.get("ambiguous")
                or not row["name"].strip()
                or "nameOptions" in row and row["name"] not in row["nameOptions"]):
            raise ValueError(f"unresolved FC2 identity: {number}")
        if ("stars" in row and (type(row["stars"]) is not int or row["stars"] not in range(1, 8))
                or "attribute" in row and row["attribute"] not in puzzle_rules.ATTRIBUTES
                or any(type(row[k]) is not int or row[k] < 1 for k in STATS if k in row)
                or any(k in row for k in row.get("disputed", []))):
            raise ValueError(f"invalid FC2 data: {number}")
        result[model] = row
    return result


def candidates(db):
    result = {}
    for key, model in db.execute("""
            SELECT c.id,c.model_id FROM characters c JOIN seed.characters s ON s.id=c.id
            JOIN character_parameters p ON p.id=c.id AND p.em_id=c.id AND p.model_id=c.model_id
                AND p.em_name=c.name AND p.star_id=c.star_id AND c.collection_no=p.book_no
            WHERE c.model_id IN
                (SELECT model_id FROM characters GROUP BY model_id HAVING count(*)=1)"""):
        result[model] = key
    return result


def ability(label, known):
    if label in known:
        return known[label]
    name, level = re.fullmatch(r"(.*?)(?:LV(\d+))?", label).groups()
    level = int(level) if level else None
    item = dict(name=name, level=level, description="")
    # FC2 能力一覧 gives the attacking color for each flag, not the wearer's color.
    if level in (1, 2, 3, 4, 9) and name.endswith("の旗印") and name[:-3] in research.COLORS:
        target = dict(zip("炎氷嵐聖魔", "嵐炎氷魔聖"))[name[0]]
        item.update(rates={target: (100 - 5 * level) / 100},
                    description=f"{target}属性からの被ダメージを{5 * level}%軽減する。")
    if name.startswith("属性特攻・") and name[5:] in research.COLORS and level in (2, 3, 4):
        item["description"] = f"{name[5:]}属性の敵への自身の攻撃力を{level * 25}%上げる。"
    if name in ("命の召喚", "命の休息"):
        direction = "易く" if name == "命の召喚" else "難く"
        grade = "（" + "小中大"[level - 1] + "）" if level in (1, 2, 3) else ""
        item["description"] = f"回復ブロックが補充され{direction}なる{grade}。"
    if name == "名称未詳・高HP回避":
        item["description"] = "HPが高いほど攻撃を回避しやすくなる。"
    if re.fullmatch(r"[炎氷嵐聖魔]の(休息|召喚|円陣)", name):
        item["rates"] = {name[0]: None}  # Existing test-compatible estimate.
    if not item["description"]:
        item["description"] = skill_research.lookup(label)[1]
    return item


def slots(row):
    """A reported skill belongs in its original slot even when the unlock level is unknown."""
    skills = row.get("skills", [])
    if len(skills) > 4:
        raise ValueError("too many FC2 skill slots")
    for i, label in enumerate(skills):
        if label:
            yield i, label.split(" [+")[0]


def install_skills(db, rows, *, add_only=False):
    famitsu = json.loads((ROOT / "frontend/src/characters/famitsu.json").read_text(encoding="utf-8"))
    known = {research.skill_name(r["skill"]): r["skill"] for r in famitsu.values() if r.get("skill")}
    records, _ = definitions.read_connection(db)
    existing = {s["name"]: s for s in records[2] if s["kind"] == "skill"}
    effects = {s["id"]: s["param"] for s in records[3]}
    needed = {label for row in rows for _, label in slots(row)}
    additions = []
    ids = {label: entry["id"] for label, entry in existing.items()}
    for label in sorted(needed | {""}):
        skill = ability(label, known)
        entry = existing.get(label)
        if entry is None:
            additions.append(skill)
            continue
        if add_only:
            continue
        if skill["name"] in ("命の召喚", "命の休息") and entry["description"] in (
                "", puzzle_rules.description(3), puzzle_rules.description(14)):
            db.execute("UPDATE skills SET description=? WHERE id=?", (skill["description"], entry["id"]))
        if skill["name"] in ("命の休息", "梨汁ブシャー:;:.,*;", "戦術の達人", "交渉の達人", "斥候の達人", "登用の達人", "鋼鉄の槍"):
            effect = research.skill_effect(skill)
            if effects[entry["effect_id"]] != effect:
                research._write_effect(db, entry["effect_id"], effect)
    ids.update(research.add_skills(db, records, additions))
    if not add_only:
        fill_poster_descriptions(db)
    return ids


def supplement(db, key, row, ids, specials, previous=None):
    def params(prefix):
        cursor = db.execute(f"SELECT * FROM {prefix}.character_parameters WHERE id=?", (key,))
        return dict(zip((column[0] for column in cursor.description), cursor.fetchone()))

    old, seed = params("main"), params("seed")
    # A model moved away from another identified card must not inherit its
    # name, stats or ability. Clear only values attributable to that card.
    changes = {}
    if previous and old["em_name"] in previous.get("nameOptions", [previous["name"]]):
        fields = {col: previous[k] for k, col in STATS.items() if k in previous}
        fields["em_name"] = old["em_name"]
        if "special" in previous:
            fields["special_id"] = specials[previous["special"]]
        for source in [previous, *previous.get("skillReports", [])]:
            for i, label in enumerate(source.get("skills", [])):
                field = f"skill_{i + 1}"
                if label and old[field] == ids.get(label.split(" [+")[0]):
                    fields[field] = old[field]
        for field, value in fields.items():
            if old[field] == value:
                changes[field] = seed[field]
    # Use the Wiki default for unedited cards, keeping the editor's choice on reimport.
    current = changes.get("em_name", old["em_name"]).strip()
    if not row.get("nameOptions") or not current or re.fullmatch(r"Character [0-9]+", current):
        changes["em_name"] = row["name"]
    if "stars" in row:
        changes["star_id"] = 0 if row["stars"] == 1 else row["stars"]
    if "attribute" in row:
        changes["em_attribute"] = puzzle_rules.ATTRIBUTES.index(row["attribute"])
    effective = character_growth.with_estimates(row)
    for field, column in STATS.items():
        if field in row or (field in effective and old[column] == seed[column]):
            changes[column] = effective[field]
    identity = f"collection No.{row['number']}" if "number" in row else f"model {old['model_id']}"
    # Test compatibility: a missing endpoint uses the reported endpoint if
    # the template would invert growth. Never replace a manual endpoint.
    for _, _, prefix, _ in character_growth.PAIRS:
        low, high = prefix + "mini", prefix + "max"
        if changes.get(low, old[low]) <= changes.get(high, old[high]):
            continue
        if low in changes and high in changes:
            raise ValueError(f"invalid growth for {identity}")
        if low in changes and old[high] == seed[high]:
            changes[high] = changes[low]
        elif high in changes and old[low] == seed[low]:
            changes[low] = changes[high]
        else:
            raise ValueError(f"conflicting growth endpoints for {identity}")
    if "em_hpmini" in changes and old["em_hpnow"] in (seed["em_hpnow"], old["em_hpmini"]):
        changes["em_hpnow"] = changes["em_hpmini"]
    if "special" in row and not db.execute(
            "SELECT 1 FROM character_special_overrides WHERE id=?", (key,)).fetchone():
        changes["special_id"] = specials[row["special"]]
    for i in range(1, 5):
        field = f"skill_{i}"
        if old[field] == seed[field]:
            changes[field] = ids[""]
    for i, label in slots(row):
        changes[f"skill_{i + 1}"] = ids[label]
    changes = {k: v for k, v in changes.items() if old[k] != v}
    if not changes:
        return False
    db.execute("UPDATE characters SET name=?,star_id=? WHERE id=?",
               (changes.get("em_name", old["em_name"]), changes.get("star_id", old["star_id"]), key))
    columns = ",".join(f"{k}=?" for k in changes)
    db.execute(f"UPDATE character_parameters SET {columns} WHERE id=?", (*changes.values(), key))
    return True


def paired_slots(db, targets, keys):
    """Test-compatible book slots for paired models without a numbered card."""
    renamed = set()
    for row in json.loads(FC2.with_name("fc2_slots.json").read_text(encoding="utf-8")):
        model = row["model"]
        if model in targets or model not in keys or model == row["pairedModel"]:
            raise ValueError(f"invalid paired model {model}")
        key = keys[model]
        character = db.execute("""
            SELECT c.name,c.collection_no,s.name FROM characters c
            JOIN seed.characters s ON s.id=c.id AND s.model_id=c.model_id WHERE c.id=?
        """, (key,)).fetchone()
        if not character:
            raise ValueError(f"inconsistent paired model {model}")
        name, current, original = character
        expected = row.get("name", f"Character {model}")
        if current != row["number"] and name != expected and name != f"Character {model}":
            if name != original or "name" not in row:
                raise ValueError(f"conflicting character for collection No.{current}")
            db.execute("UPDATE characters SET name=? WHERE id=?", (expected, key))
            db.execute("UPDATE character_parameters SET em_name=? WHERE id=?", (expected, key))
            renamed.add(model)
        targets[model] = row["number"]
    return renamed


def special_ids(db):
    return {name: key for key, name, geo in db.execute("""
        SELECT s.id,s.name,e.em_geo FROM specials s JOIN special_effects e ON e.id=s.effect_id""")
            if 1 <= geo <= len(puzzle_rules.SPECIALS) and puzzle_rules.SPECIALS[geo - 1][1] == name}


def import_portraits(db):
    """Test compatibility. Apply unnumbered evidence only to untouched definitions."""
    keys = candidates(db)
    pristine = {r[0] for r in db.execute("""
        SELECT id FROM (SELECT * FROM character_parameters INTERSECT SELECT * FROM seed.character_parameters)
        EXCEPT SELECT id FROM character_special_overrides""")}
    rows = {model: row for model, row, _ in portrait_matches.evidence() if keys.get(model) in pristine}
    if not rows:
        return []
    ids = install_skills(db, rows.values(), add_only=True)
    specials = special_ids(db)
    if any(row.get("special") == "なし" for row in rows.values()):
        empty = db.execute("SELECT id FROM specials WHERE name='なし'").fetchall()
        if len(empty) > 1:
            raise ValueError("ambiguous empty special")
        specials["なし"] = empty[0][0] if empty else no_special(db)
    return [model for model, row in rows.items() if supplement(db, keys[model], row, ids, specials)]


def import_rows(db, rows):
    active = reviewed(rows)
    keys = candidates(db)
    if not active.keys() <= keys.keys():
        raise ValueError(f"unavailable FC2 models: {sorted(active.keys() - keys.keys())}")
    targets = {m: r["number"] for m, r in active.items()}
    books = {row["number"]: row for row in active.values()}
    previous = {m: books[n] for m, n in db.execute("SELECT model_id,collection_no FROM characters")
                if m in active and n in books and targets[m] != n}
    changed = paired_slots(db, targets, keys)
    variants = json.loads((ROOT / "docs/character_variants.json").read_text(encoding="utf-8"))
    inferred = {int(m): (r["name"] + "＋", 0) for m, r in variants.items() if not r["name"].endswith("＋")}
    for file in ("character_atlas", "character_supplement"):
        evidence = json.loads((ROOT / f"docs/{file}.json").read_text(encoding="utf-8"))
        for model, entry in evidence.get("models", evidence).items():
            inferred[int(model)] = (entry["name"], entry.get("stars", 0))
    changed.update(research.assign_numbers(db, targets, keys, inferred=inferred))
    # The printed No. is sufficient to import data. An independent model
    # comparison is only needed to change which portrait occupies that No.
    by_number = {no: m for no, m in db.execute("SELECT collection_no,model_id FROM characters") if m in keys}
    pending = []
    for row in rows:
        if row.get("ambiguous") or "model" in row:
            continue
        number = row["number"]
        if number not in by_number:
            raise ValueError(f"unavailable collection No.{number}")
        pending.append(dict(row, model=by_number[number]))
    active = reviewed([*active.values(), *pending])
    screens = json.loads((ROOT / "docs/character_screens.json").read_text(encoding="utf-8"))
    for no, screen in screens.items():
        model = by_number.get(int(no))
        if model in targets and model not in active and screen.get("name"):
            # A paired slot with no FC2 card can still have a numbered screenshot.
            active[model] = dict(screen, model=model, number=int(no))
    if character_growth.complete_panel(db) is not None:
        changed.add(3435)
    ids = install_skills(db, active.values())
    specials = special_ids(db)
    materials = []
    for model, row in active.items():
        key = keys[model]
        if supplement(db, key, row, ids, specials, previous.get(model)):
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
    return sorted(changed)


def restore(path, *, commit=False, portraits_only=False):
    path = Path(path).resolve(strict=True)
    if path.samefile(definitions.DEFAULT_PATH):
        raise ValueError("cannot change the bootstrap database")
    rows = json.loads(FC2.read_text(encoding="utf-8"))
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        if definitions._validated_version(db, path) != definitions.SCHEMA_VERSION:
            raise ValueError("FC2 requires a v8 definition database")
        db.execute("ATTACH DATABASE ? AS seed", (definitions.DEFAULT_PATH.as_uri() + "?mode=ro",))
        db.execute("BEGIN IMMEDIATE")
        result = [] if portraits_only else import_rows(db, rows)
        result.extend(import_portraits(db))
        updated, indexes = definitions.read_connection(db)
        character_definitions.parse(*updated, indexes=indexes)
        if commit:
            db.commit()
        else:
            db.rollback()
        return sorted(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=ROOT / "runtime")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--portraits-only", action="store_true", help="only fill reviewed missing-avatar forms")
    args = parser.parse_args()
    database = args.runtime / "definitions.sqlite"
    if args.apply:
        with tempfile.NamedTemporaryFile(dir=args.runtime, prefix="definitions.fc2.", suffix=".bak",
                                         delete=False) as backup:
            print("Backup", backup.name)
        with closing(sqlite3.connect(database.resolve(strict=True).as_uri() + "?mode=ro", uri=True)) as db:
            with closing(sqlite3.connect(backup.name)) as output:
                db.backup(output)
    changed = restore(database, commit=args.apply, portraits_only=args.portraits_only)
    print("Applied" if args.apply else "Preview", len(changed), "models")
