"""Replay reviewed group portraits after restore_posters. Inferences are test-compatible."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

import character_definitions
from database import core, definitions
from database.paths import DatabasePaths
import puzzle_rules
from tools.restore_posters import skill_slots
from tools.poster_panels import reconcile

ROOT = Path(__file__).resolve().parents[1]


def read(file):
    return json.loads((ROOT / file).read_text(encoding="utf-8"))


def import_rows(db, data, quests, guides):
    db.execute("ATTACH DATABASE ? AS seed", (definitions.DEFAULT_PATH.as_uri() + "?mode=ro",))
    db.execute("BEGIN IMMEDIATE")
    blocked = {r[0] for r in db.execute("""SELECT char_id FROM character_instances
        UNION SELECT char_id FROM stored_characters UNION SELECT id FROM character_special_overrides""")}
    if db.execute("SELECT 1 FROM definitions.sqlite_master WHERE name='resource_only_characters'").fetchone():
        blocked.update(r[0] for r in db.execute("SELECT id FROM definitions.resource_only_characters"))
    models = {m: key for m, key in db.execute(
        "SELECT model_id,min(id) FROM characters GROUP BY model_id HAVING count(*)=1")}
    # Ignore the artwork column when checking displaced, otherwise untouched templates.
    columns = [r[1] for r in db.execute("PRAGMA definitions.table_info(character_parameters)")
               if r[1] not in ("model_id", "em_name")]
    fields = ",".join(columns)
    pristine = {r[0] for r in db.execute(f"""SELECT id FROM
        (SELECT {fields} FROM character_parameters INTERSECT SELECT {fields} FROM seed.character_parameters)""")}
    changed = set()
    skills = []

    def put(key, model, name, row):
        star = row.get("stars")
        attr = puzzle_rules.ATTRIBUTES.index(row["attribute"]) if "attribute" in row else None
        db.execute("UPDATE characters SET name=?,model_id=?,star_id=coalesce(?,star_id) WHERE id=?",
                   (name, model, star, key))
        db.execute("""UPDATE character_parameters SET em_name=?,model_id=?,star_id=coalesce(?,star_id),
            em_attribute=coalesce(?,em_attribute),cost=coalesce(?,cost) WHERE id=?""",
                   (name, model, star, attr, row.get("estimatedCost"), key))
        models[model] = key
        changed.add(key)
        if "skills" in row:
            skills.append((key, row))

    def current(key):
        return db.execute("""SELECT c.name,c.star_id,c.model_id FROM characters c
            JOIN character_parameters p ON p.id=c.id WHERE c.id=? AND c.collection_visible=1
            AND p.em_name=c.name AND p.model_id=c.model_id AND p.star_id=c.star_id""", (key,)).fetchone()

    # Resolve No.4889 before reusing its displaced model for No.4679.
    displaced = {4528: "識者・シャクシャイン", 4530: "忍者・田中新兵衛"}
    for section, source in (("quests", quests), ("guides", guides)):
        for raw in sorted(data[section], key=int, reverse=True):
            number = int(raw)
            model = data[section][raw]
            donor = models.get(model)
            target = db.execute("SELECT id FROM characters WHERE collection_no=?", (number,)).fetchone()
            if not target or not donor or donor == target[0] or blocked.intersection((target[0], donor)):
                continue
            key = target[0]
            a, b = current(key), current(donor)
            if not a or not b or donor not in pristine or b[1] or not b[0].startswith("Character "):
                continue
            name, star, old = a
            if models.get(old) != key or key != old:
                continue
            row = source[raw]
            if section == "quests":
                if (name, star) != (row["name"], row["stars"]):
                    continue
                put(key, model, "船乗り・男谷信友" if number == 6117 else name, {})
            else:
                if row.get("conflict") or key not in pristine or star or name != displaced.get(number, f"Character {key}"):
                    continue
                put(key, model, row["name"], row)
            put(donor, old, displaced.get(number, f"Character {old}"), {})

    for raw, row in data["models"].items():
        model = int(raw)
        key = models.get(model)
        if key is None or key in blocked:
            continue
        info = current(key)
        if not info or info[1] or info[2] != model:
            continue
        if info[0] == row["name"]:
            if row.get("stars"):
                put(key, model, row["name"], {"stars": row["stars"]})
        elif key in pristine and info[0].startswith("Character "):
            put(key, model, row["name"], row)
    # A later reward card can complete a previously matched portrait.
    for raw, card in read("docs/character_post_matches.json").items():
        if not {"cost", "maxHp", "maxAttack", "maxRecovery", "special", "stars"} <= card.keys():
            continue
        model = card["model"]
        key = models.get(model)
        if key is None or key in blocked or current(key) != (card["name"], card["stars"], model):
            continue
        specials = db.execute("SELECT id FROM specials WHERE name=?", (card["special"],)).fetchall()
        if len(specials) != 1:
            raise ValueError(f"ambiguous or missing special for No.{raw}")
        # Only replace seed values. Never overwrite an edited stat or special.
        result = db.execute("""UPDATE character_parameters AS p SET
            cost=?,em_hpmax=?,em_atmax=?,em_remax=?,special_id=?
            WHERE p.id=? AND EXISTS (
                SELECT 1 FROM characters c JOIN seed.character_parameters s ON s.id=c.id
                WHERE c.id=p.id AND c.collection_no=? AND p.cost=s.cost AND p.em_hpmax=s.em_hpmax
                AND p.em_atmax=s.em_atmax AND p.em_remax=s.em_remax AND p.special_id=s.special_id
            )""", (card["cost"], card["maxHp"], card["maxAttack"], card["maxRecovery"],
                   specials[0][0], key, int(raw)))
        if result.rowcount:
            changed.add(key)
    # Reviewed sparkle pairs are a naming convention only. Never propagate stats.
    variants = read("docs/character_variants.json")
    for raw, row in variants.items():
        target = int(raw)
        source = row["source"]
        key = models.get(target)
        anchor = models.get(source)
        if key not in pristine or key in blocked or anchor is None:
            continue
        original = current(anchor)
        if not original or original[0] != row["name"] or current(key) != (f"Character {target}", 0, target):
            continue
        name = original[0]
        if name.endswith(("＋", "+")):
            name = name[:-1]
        else:
            name += "＋"
        db.execute("UPDATE characters SET name=? WHERE id=?", (name, key))
        db.execute("UPDATE character_parameters SET em_name=? WHERE id=?", (name, key))
        changed.add(key)
    skill_slots(db, skills)
    previous = {**read("docs/character_posters.json"), **data["models"]}
    changed.update(reconcile(db, read("docs/character_panels.json"), previous, models, blocked, pristine))
    records, indexes = definitions.read_connection(db)
    character_definitions.parse(*records, indexes=indexes)
    return sorted(changed)


def restore(paths, commit=False):
    if paths.definitions.samefile(definitions.DEFAULT_PATH):
        raise ValueError("cannot edit the bootstrap database")
    with core.connect(paths) as db:
        before = db.total_changes
        keys = import_rows(db, read("docs/character_supplement.json"),
                           read("frontend/src/characters/quest.json"), read("docs/character_guides.json"))
        if commit and (keys or db.total_changes > before):
            with tempfile.NamedTemporaryFile(dir=paths.definitions.parent, prefix="definitions.groups.",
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
