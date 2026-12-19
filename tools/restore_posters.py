"""Import reviewed poster panels, keeping unknown values at their test-compatible defaults."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import tempfile

import character_definitions
from database import core, definitions
from database.paths import DatabasePaths
import puzzle_rules
from restore_characters import add_skills

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / "docs" / name).read_text(encoding="utf-8"))


def skill_slots(db, rows):
    """Only reuse exact skill names. New text-only definitions have no guessed multipliers."""
    entries = {}
    slots = {}
    for key, row in rows:
        if "skills" not in row:
            continue
        slots[key] = []
        for label in row["skills"]:
            match = re.fullmatch(r"(.*?)(?: LV(\d+))?(?: \[\+(\d+)\])?", label)
            name, level, threshold = match.groups()
            full = name + ("LV" + level if level else "")
            entries[full] = dict(name=name, level=int(level) if level else None, description="")
            slots[key].append((full, int(threshold or 0)))
    if not slots:
        return
    records, _ = definitions.read_connection(db)
    ids = {s["name"]: s["id"] for s in records[2] if s["kind"] == "skill"}
    ids.update(add_skills(db, records, [entry for name, entry in entries.items() if name not in ids]))
    for key, labels in slots.items():
        for index, (name, threshold) in enumerate(labels, 1):
            if index > 4:
                raise ValueError("too many skills")
            db.execute(f"UPDATE character_parameters SET skill_{index}=? WHERE id=?", (ids[name], key))
            if index > 1:
                db.execute(f"UPDATE character_parameters SET awake_skill_{index-1}=? WHERE id=?",
                           (threshold, key))


def import_rows(db, models, guides):
    db.execute("ATTACH DATABASE ? AS seed", (definitions.DEFAULT_PATH.as_uri() + "?mode=ro",))
    db.execute("BEGIN IMMEDIATE")
    blocked = {r[0] for r in db.execute("""SELECT char_id FROM character_instances
        UNION SELECT char_id FROM stored_characters UNION SELECT id FROM character_special_overrides""")}
    if db.execute("SELECT 1 FROM definitions.sqlite_master WHERE name='resource_only_characters'").fetchone():
        blocked.update(r[0] for r in db.execute("SELECT id FROM definitions.resource_only_characters"))
    eligible = {r[0] for r in db.execute("""SELECT c.id FROM
        (SELECT * FROM characters INTERSECT SELECT * FROM seed.characters) c JOIN
        (SELECT * FROM character_parameters INTERSECT SELECT * FROM seed.character_parameters) p ON c.id=p.id
        WHERE c.collection_visible=1 AND c.name='Character '||c.model_id AND c.star_id=0""")} - blocked
    unique = {m: key for m, key in db.execute(
        "SELECT model_id,min(id) FROM characters GROUP BY model_id HAVING count(*)=1")}
    changed = []
    # Resolve numbered records before filling any displaced placeholder artwork.
    for raw, row in sorted(models.items(), key=lambda item: "guideNo" not in item[1]):
        model = int(raw)
        key = unique.get(model)
        if key is None or key in blocked:
            continue
        name = row["name"]
        star = row["stars"]
        number = row.get("guideNo") or row.get("questNo")
        if number:
            target = db.execute("SELECT id,name,model_id,star_id FROM characters WHERE collection_no=?",
                                (number,)).fetchone()
            if not target or target[0] in blocked or target[0] == key:
                continue
            other, title, old, rarity = target
            if unique.get(old) != other:
                continue
            if "questNo" in row:
                if key not in eligible or title != name or rarity != star or other != old:
                    continue
                if not db.execute("""SELECT 1 FROM character_parameters p JOIN seed.character_parameters s
                    ON p.id=s.id WHERE p.id=? AND p.cost=s.cost AND p.em_hpmax=s.em_hpmax
                    AND p.em_atmax=s.em_atmax AND p.em_remax=s.em_remax AND p.special_id=s.special_id""",
                                  (other,)).fetchone():
                    continue
            else:
                guide = guides[str(number)]
                if (guide["name"], guide["stars"]) != (name, star) or guide.get("conflict"):
                    raise ValueError(f"guide mismatch No.{number}")
                if other not in eligible or "guideNo" in models.get(str(old), {}):
                    continue
                row = dict(row, skills=guide["skills"])
                if key not in eligible:
                    # Only undo the exact name-only association from the previous X import.
                    if "post" not in row or not db.execute("""SELECT 1 FROM characters c JOIN
                            character_parameters p ON c.id=p.id JOIN seed.characters s ON s.id=c.id
                            WHERE c.id=? AND c.name=? AND c.star_id=0 AND c.model_id=s.model_id
                            AND c.collection_no=s.collection_no AND p.em_name=c.name""", (key, name)).fetchone():
                        continue
                    current = list(db.execute("SELECT * FROM character_parameters WHERE id=?", (key,)).fetchone())
                    seed = list(db.execute("SELECT * FROM seed.character_parameters WHERE id=?", (key,)).fetchone())
                    columns = [r[1] for r in db.execute("PRAGMA definitions.table_info(character_parameters)")]
                    seed[columns.index("em_name")] = name
                    if current != seed:
                        continue
                    eligible.add(key)
                    db.execute("UPDATE characters SET name=? WHERE id=?", (f"Character {model}", key))
                    db.execute("UPDATE character_parameters SET em_name=? WHERE id=?", (f"Character {model}", key))
            # Leave both IDs and collection numbers intact, exchange artwork with the empty template.
            for dest, new_model in ((key, old), (other, model)):
                db.execute("UPDATE characters SET model_id=? WHERE id=?", (new_model, dest))
                db.execute("UPDATE character_parameters SET model_id=? WHERE id=?", (new_model, dest))
            unique[old], unique[model] = key, other
            eligible.discard(other)
            key = other
        elif key not in eligible:
            continue
        attr = puzzle_rules.ATTRIBUTES.index(row["attribute"]) if "attribute" in row else None
        specials = db.execute("SELECT id FROM specials WHERE name=?", (row.get("special"),)).fetchall()
        special = specials[0][0] if len(specials) == 1 else None
        db.execute("UPDATE characters SET name=?,star_id=? WHERE id=?", (name, star, key))
        db.execute("""UPDATE character_parameters SET em_name=?,star_id=?,em_attribute=coalesce(?,em_attribute),
            cost=coalesce(?,cost),em_hpmax=coalesce(?,em_hpmax),em_atmax=coalesce(?,em_atmax),
            em_remax=coalesce(?,em_remax),special_id=coalesce(?,special_id) WHERE id=?""",
                   (name, star, attr, row.get("cost"), row.get("maxHp"), row.get("maxAttack"),
                    row.get("maxRecovery"), special, key))
        changed.append((key, row))
    skill_slots(db, changed)
    records, indexes = definitions.read_connection(db)
    character_definitions.parse(*records, indexes=indexes)
    return [key for key, _ in changed]


def restore(paths, commit=False):
    if paths.definitions.samefile(definitions.DEFAULT_PATH):
        raise ValueError("cannot edit the bootstrap database")
    with core.connect(paths) as db:
        keys = import_rows(db, read("character_posters.json"), read("character_guides.json"))
        if commit and keys:
            with tempfile.NamedTemporaryFile(dir=paths.definitions.parent, prefix="definitions.posters.",
                                             suffix=".bak", delete=False) as backup:
                print("Backup", backup.name)
            with closing(sqlite3.connect(paths.definitions.as_uri() + "?mode=ro", uri=True)) as source:
                with closing(sqlite3.connect(backup.name)) as dest:
                    source.backup(dest)
            db.commit()
        else:
            db.rollback()
        return keys


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    paths = DatabasePaths(ROOT / "runtime/users.sqlite", ROOT / "runtime/definitions.sqlite")
    print("Applied" if args.apply else "Preview", len(restore(paths, args.apply)))
