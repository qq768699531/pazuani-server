"""Apply the reviewed Moffani names, attributes and stars last. Test compatibility only."""
import argparse
from contextlib import closing
from pathlib import Path
import re
import sqlite3

import character_definitions
from character_collection import is_costume
from database import definitions
import moffani

ROOT = Path(__file__).resolve().parents[1]


def restore(path, *, commit=False):
    path = Path(path).resolve(strict=True)
    if path.samefile(definitions.DEFAULT_PATH):
        raise ValueError("cannot edit the bootstrap database")
    rows = moffani.records()
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        if definitions._validated_version(db, path) != definitions.SCHEMA_VERSION:
            raise ValueError("expected v8 definition database")
        db.execute("BEGIN IMMEDIATE")
        with closing(sqlite3.connect(definitions.DEFAULT_PATH.as_uri() + "?mode=ro", uri=True)) as seed:
            defaults = dict(seed.execute("SELECT id,name FROM characters"))
        changes, seen = [], set()
        for key, model, number, name, star, attr, portrait, book, label, tier in db.execute("""
                SELECT c.id,c.model_id,c.collection_no,c.name,c.star_id,p.em_attribute,
                       p.model_id,p.book_no,p.em_name,p.star_id
                FROM characters c LEFT JOIN character_parameters p USING(id)"""):
            row = rows.get(model)
            if not row or not moffani.reviewed(row):
                continue
            if (model in seen or (model, number, name, star) != (portrait, book, label, tier)
                    or is_costume(key, {"model_id": model})):
                raise ValueError(f"ambiguous or inconsistent model {model}")
            seen.add(model)
            # Keep editor choices, including the explicitly selected FC2 spelling for No.116.
            new_name = name
            if name in (row["previous_name"], defaults.get(key)) or re.fullmatch(r"Character [0-9]+", name):
                new_name = "幻聖果心居士" if (number, model) == (116, 116) else row["Japanese"]
            stars = int(row["Rarity"])
            values = new_name, 0 if stars == 1 else stars, int(row["Attribute"]) - 1
            if values != (name, star, attr):
                changes.append((*values, key))
        db.executemany("UPDATE characters SET name=?,star_id=? WHERE id=?",
                       ((name, star, key) for name, star, _, key in changes))
        db.executemany("UPDATE character_parameters SET em_name=?,star_id=?,em_attribute=? WHERE id=?", changes)
        records, indexes = definitions.read_connection(db)
        character_definitions.parse(*records, indexes=indexes)
        if commit:
            db.commit()
        else:
            db.rollback()
        return sorted(key for *_, key in changes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=ROOT / "runtime/definitions.sqlite")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    changed = restore(args.database, commit=args.apply)
    print("Applied" if args.apply else "Preview", len(changed), "characters")
