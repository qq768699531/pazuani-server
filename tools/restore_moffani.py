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
        pairs = moffani.shiny_pairs()
        labels = {m: dict(name=title, attribute=attr)
                  for m, _, title, attr, _ in moffani.portrait_labels()}
        labels.update(moffani.extra_portraits())
        relevant = pairs.keys() | moffani.OTHER_BASES.keys() | moffani.SAME_FORMS.keys() | labels.keys()
        current, desired = {}, {}
        for key, model, number, name, star, attr, portrait, book, label, tier in db.execute("""
                SELECT c.id,c.model_id,c.collection_no,c.name,c.star_id,p.em_attribute,
                       p.model_id,p.book_no,p.em_name,p.star_id
                FROM characters c LEFT JOIN character_parameters p USING(id)"""):
            row = rows.get(model)
            if model not in relevant and (not row or not moffani.reviewed(row)):
                continue
            if (model in current or (model, number, name, star) != (portrait, book, label, tier)
                    or is_costume(key, {"model_id": model})):
                raise ValueError(f"ambiguous or inconsistent model {model}")
            current[model] = key, name, star, attr
            if model in pairs:
                continue
            if model in labels:
                if re.fullmatch(r"Character [0-9]+", name):
                    match = labels[model]
                    attribute = "炎氷嵐聖魔".index(match["attribute"]) if "attribute" in match else attr
                    rarity = match.get("stars", star)
                    desired[model] = match["name"], 0 if rarity == 1 else rarity, attribute
                continue
            title, stars, attribute = moffani.base_fields(model)
            known = {defaults.get(key), title}
            if model in moffani.MISLABELED:
                known.add(title + "＋")
            if row:
                known.update((row["previous_name"], row["Japanese"]))
            if name not in known and not re.fullmatch(r"Character [0-9]+", name):
                title = name
            desired[model] = title, stars, attribute

        # Resolve after all originals, regardless of database order or displaced IDs.
        for model, (base, pair) in pairs.items():
            key, name, _, _ = current[model]
            title, stars, attribute = desired[base]
            canonical = moffani.base_fields(base)[0]
            known = {defaults.get(key), pair["previous"], canonical + "＋", canonical + "+"}
            if base in moffani.SELECTED:
                known.add(rows[base]["Japanese"] + "＋")
            # An editor may have selected a spelling on the shiny form first.
            if name not in known and not re.fullmatch(r"Character [0-9]+", name) and title == canonical:
                title = name.rstrip("＋+")
                desired[base] = title, stars, attribute

        # Finish the whole group after processing spelling choices on duplicate portraits.
        for model, (base, _) in pairs.items():
            title, stars, attribute = desired[base]
            desired[model] = title + "＋", stars, attribute
        changes = [(*values, current[model][0]) for model, values in desired.items()
                   if current[model][1:] != values]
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
