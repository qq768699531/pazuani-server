"""Import reviewed poster panels, keeping unknown values at their provisional defaults."""
import argparse
from pathlib import Path
import re
from tools.research_db import configured, research_transaction

from tools.character_data.character_sources import research_data
from game import character_definitions
from database import definitions, tables
from game import puzzle_rules
from tools import skill_research
from tools.restore_characters import add_skills

ROOT = Path(__file__).resolve().parents[1]


def fill_poster_descriptions(db):
    """Fill only unambiguous, blank text. Keep the assigned skills and effect records intact."""
    text = {label: skill_research.poster_text(row) for label, row in skill_research.POSTERS.items()}
    text.update({name: text[label] for name, label in skill_research.ALIASES.items()})
    missing = db.execute("""SELECT name,min(id) FROM skills GROUP BY name
                            HAVING count(*)=1 AND trim(min(description))=''""").fetchall()
    db.executemany("UPDATE skills SET description=%s WHERE id=%s",
                   [(text[name], key) for name, key in missing if name in text])


def skill_slots(db, rows):
    """Reuse exact names and levels. The shared importer binds types without inventing rates."""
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
        if len(labels) > 4:
            raise ValueError("too many skills")
        if labels:
            db.change(tables.CharacterSkills, {f"skill_{i}": ids[name] for i, name in enumerate(labels, 1)}, id=key)


def _matched_poster(db, row, eligible, key, target, guides, number, models, model):
    other, title, old, rarity = target
    name, star = row["name"], row["stars"]
    if "questNo" in row:
        if key not in eligible or title != name or rarity != star or other != old:
            return None
    else:
        guide = guides[str(number)]
        if (guide["name"], guide["stars"]) != (name, star) or guide.get("conflict"):
            raise ValueError(f"guide mismatch No.{number}")
        if other not in eligible or "guideNo" in models.get(str(old), {}):
            return None
        row = dict(row, skills=guide["skills"])
        if key not in eligible:
            # Only undo the exact name-only association from the previous X import.
            if "post" not in row or not db.execute("""SELECT 1 FROM characters c JOIN
                    character_parameters p ON c.id=p.id JOIN seed_characters s ON s.id=c.id
                    JOIN character_models m ON m.id=c.id JOIN seed_character_models sm ON sm.id=c.id
                    WHERE c.id=%s AND c.name=%s AND c.star_id=0 AND m.model_id=sm.model_id
                    AND c.collection_no=s.collection_no""", (key, name)).fetchone():
                return None
            current = list(db.execute("SELECT * FROM character_parameters JOIN character_skills USING(id) WHERE id=%s", (key,)).fetchone())
            seed = list(db.execute("SELECT * FROM seed_character_parameters JOIN seed_character_skills USING(id) WHERE id=%s", (key,)).fetchone())
            if current != seed:
                return None
            eligible.add(key)
            db.execute("UPDATE characters SET name=%s WHERE id=%s", (f"Character {model}", key))
    return row


# [海报证据](../docs/POSTERS.md) 的左右栏可分别对应进化前后。不要把右栏满级值套给左栏形态。
def import_rows(db, models, guides):


    eligible = {r[0] for r in db.execute("""SELECT c.id FROM
        characters c JOIN character_models m USING(id)
        WHERE c.name=CONCAT('Character ',m.model_id) AND c.star_id=0""")}
    unique = {m: key for m, key in db.execute(
        "SELECT model_id,min(id) FROM character_models GROUP BY model_id HAVING count(*)=1")}
    # Split posters show the evolved form's maxima. Only the panel importer
    # can associate these values with the correct stage.
    split_stats = {str(panel["statsFrom"]) for panel in research_data.panels.values()
                   if "statsFrom" in panel}
    changed = []
    # Resolve numbered records before filling any displaced placeholder artwork.
    for raw, row in sorted(models.items(), key=lambda item: "guideNo" not in item[1]):
        model = int(raw)
        key = unique.get(model)
        if key is None:
            continue
        if raw in split_stats:
            row = {k: v for k, v in row.items() if k not in ("maxHp", "maxAttack", "maxRecovery")}
        name = row["name"]
        star = row["stars"]
        number = row.get("guideNo") or row.get("questNo")
        if number:
            target = db.execute("SELECT id,name,model_id,star_id FROM characters JOIN character_models USING(id) WHERE collection_no=%s",
                                (number,)).fetchone()
            if not target or target[0] == key:
                continue
            other, _, old, _ = target
            if unique.get(old) != other:
                continue
            row = _matched_poster(db, row, eligible, key, target, guides, number, models, model)
            if row is None:
                continue
            # Leave both IDs and collection numbers intact, exchange artwork with the empty template.
            for dest, new_model in ((key, old), (other, model)):
                db.execute("UPDATE character_models SET model_id=%s WHERE id=%s", (new_model, dest))
            unique[old], unique[model] = key, other
            eligible.discard(other)
            key = other
        elif key not in eligible:
            continue
        attr = puzzle_rules.ATTRIBUTES.index(row["attribute"]) if "attribute" in row else None
        specials = db.execute("SELECT id FROM specials WHERE name=%s", (row.get("special"),)).fetchall()
        special = specials[0][0] if len(specials) == 1 else None
        if special is not None:
            db.execute("DELETE FROM character_special_overrides WHERE id=%s", (key,))
        db.execute("UPDATE characters SET name=%s,star_id=%s WHERE id=%s", (name, star, key))
        db.execute("""UPDATE character_parameters JOIN character_skills USING(id) SET em_attribute=coalesce(%s,em_attribute),
            cost=coalesce(%s,cost),em_hpmax=coalesce(%s,em_hpmax),em_atmax=coalesce(%s,em_atmax),
            em_remax=coalesce(%s,em_remax),special_id=coalesce(%s,special_id) WHERE id=%s""",
                   (attr, row.get("cost"), row.get("maxHp"), row.get("maxAttack"),
                    row.get("maxRecovery"), special, key))
        changed.append((key, row))
    skill_slots(db, changed)
    fill_poster_descriptions(db)
    records, indexes = definitions.read_connection(db)
    character_definitions.parse(*records, indexes=indexes)
    return [key for key, _ in changed]


def restore(paths, commit=False):
    with research_transaction(paths) as db:
        keys = import_rows(db, research_data.posters, research_data.guides)
        if commit:
            db.commit()
        else:
            db.rollback()
        return keys


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--runtime", type=Path, default=ROOT / "runtime")
    args = parser.parse_args()
    with configured(args.runtime) as paths:
        print("Applied" if args.apply else "Preview", len(restore(paths, args.apply)))
