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


def fill_poster_descriptions(db):
    """Fill only unambiguous, blank text. Keep the assigned skills and effect records intact."""
    text = {}
    for label, row in read("character_poster_skills.json").items():
        # Test compatibility only. A related level does not establish this level's strength.
        description = ("（推定）" if row.get("inferred") else "") + row["description"]
        text[label] = description
        if "wikiName" in row:
            text[row["wikiName"]] = description
    missing = db.execute("""SELECT name,min(id) FROM skills GROUP BY name
                            HAVING count(*)=1 AND trim(min(description))=''""").fetchall()
    db.executemany("UPDATE skills SET description=? WHERE id=?",
                   [(text[name], key) for name, key in missing if name in text])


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
            name, level, _ = match.groups()
            full = name + ("LV" + level if level else "")
            entries[full] = dict(name=name, level=int(level) if level else None, description="")
            slots[key].append(full)
    if not slots:
        return
    records, _ = definitions.read_connection(db)
    ids = {s["name"]: s["id"] for s in records[2] if s["kind"] == "skill"}
    ids.update(add_skills(db, records, [entry for name, entry in entries.items() if name not in ids]))
    for key, labels in slots.items():
        for index, name in enumerate(labels, 1):
            if index > 4:
                raise ValueError("too many skills")
            db.execute(f"UPDATE character_parameters SET skill_{index}=? WHERE id=?", (ids[name], key))


def import_rows(db, models, guides):
    db.execute("ATTACH DATABASE ? AS seed", (definitions.DEFAULT_PATH.as_uri() + "?mode=ro",))
    db.execute("BEGIN IMMEDIATE")
    blocked = set()
    if db.execute("SELECT 1 FROM definitions.sqlite_master WHERE name='resource_only_characters'").fetchone():
        blocked.update(r[0] for r in db.execute("SELECT id FROM definitions.resource_only_characters"))
    eligible = {r[0] for r in db.execute("""SELECT c.id FROM
        characters c JOIN character_parameters p ON c.id=p.id AND c.model_id=p.model_id
        WHERE c.collection_visible=1 AND c.name='Character '||c.model_id AND c.star_id=0""")} - blocked
    unique = {m: key for m, key in db.execute(
        "SELECT model_id,min(id) FROM characters GROUP BY model_id HAVING count(*)=1")}
    # Split posters show the evolved form's maxima. Only the panel importer
    # can associate these values with the correct stage.
    split_stats = {str(panel["statsFrom"]) for panel in read("character_panels.json").values()
                   if "statsFrom" in panel}
    changed = []
    # Resolve numbered records before filling any displaced placeholder artwork.
    for raw, row in sorted(models.items(), key=lambda item: "guideNo" not in item[1]):
        model = int(raw)
        key = unique.get(model)
        if key is None or key in blocked:
            continue
        if raw in split_stats:
            row = {k: v for k, v in row.items() if k not in ("maxHp", "maxAttack", "maxRecovery")}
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
        if special is not None:
            db.execute("DELETE FROM character_special_overrides WHERE id=?", (key,))
        db.execute("UPDATE characters SET name=?,star_id=? WHERE id=?", (name, star, key))
        db.execute("""UPDATE character_parameters SET em_name=?,star_id=?,em_attribute=coalesce(?,em_attribute),
            cost=coalesce(?,cost),em_hpmax=coalesce(?,em_hpmax),em_atmax=coalesce(?,em_atmax),
            em_remax=coalesce(?,em_remax),special_id=coalesce(?,special_id) WHERE id=?""",
                   (name, star, attr, row.get("cost"), row.get("maxHp"), row.get("maxAttack"),
                    row.get("maxRecovery"), special, key))
        changed.append((key, row))
    skill_slots(db, changed)
    fill_poster_descriptions(db)
    records, indexes = definitions.read_connection(db)
    character_definitions.parse(*records, indexes=indexes)
    return [key for key, _ in changed]


def restore(paths, commit=False):
    if paths.definitions.samefile(definitions.DEFAULT_PATH):
        raise ValueError("cannot edit the bootstrap database")
    with core.connect(paths) as db:
        before = db.total_changes
        keys = import_rows(db, read("character_posters.json"), read("character_guides.json"))
        if commit and (keys or db.total_changes > before):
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
