"""Apply the reviewed commemorative edition names, attributes, stars and missing shiny skills last. Provisional only."""
import argparse
from pathlib import Path
import re
from tools.research_db import configured, research_transaction

from game import character_definitions
from game.character_collection import is_costume
from database import definitions
from game import character_reference
from game import restore_characters
from game import skill_research
from game.character_sources import research_data
from tools.restore_fc2 import install_skills, slots

ROOT = Path(__file__).resolve().parents[1]


def fill_shiny_skills(db, pairs, templates):
    """Keep independently recorded slots. Only derive missing normal/awakened skills."""
    skills, effects, _ = definitions._read_libraries(db)
    next_id = max(row["id"] for row in skills + effects) + 1
    names = {row["id"]: row["name"] for row in skills if row["kind"] == "skill"}
    ids = {name: key for key, name in names.items()}
    params = {row["id"]: row["param"] for row in effects if row["kind"] == "skill"}
    slots = {model: (key, values) for key, model, *values in db.execute(
        "SELECT id,model_id,skill_1,skill_2,skill_3,skill_4 FROM character_parameters")}
    changes = []
    for shiny, (base, _) in pairs.items():
        base_key, base_slots = slots[base]
        key, original = slots[shiny]
        target = original.copy()
        for pos, source in enumerate(base_slots):
            if (base_key, pos, source) in templates or not names[source]:
                continue
            if (key, pos, target[pos]) not in templates and names[target[pos]]:
                continue
            # Unlevelled reports establish the type only. Never assume LV1.
            match = re.fullmatch(r"(.+)LV([0-9]+)", names[source])
            if not match:
                target[pos] = source
                continue
            family, level = match[1], int(match[2]) + 1
            name = f"{family}LV{level}"
            if name not in ids:
                # use known rate rules, otherwise retain the
                # original parameters without extrapolating a new multiplier.
                effect = restore_characters.skill_effect(dict(name=family, level=level))
                if effect["em_cnattypeid"] != params[source]["em_cnattypeid"] or not any(
                        value for key, value in effect.items() if key != "em_cnattypeid"):
                    effect = params[source]
                record = dict(id=next_id, name=name, effect_id=next_id,
                              description=skill_research.lookup(name)[1])
                definitions.insert_skill_with_effect(db, record, dict(id=next_id, param=effect))
                params[next_id] = effect
                ids[name] = next_id
                next_id += 1
            if params[ids[name]]["em_cnattypeid"] != params[source]["em_cnattypeid"]:
                raise ValueError(f"inconsistent shiny skill type: {shiny} {name}")
            target[pos] = ids[name]
        if target != original:
            changes.append((*target, shiny))
    db.executemany("UPDATE character_parameters SET skill_1=?,skill_2=?,skill_3=?,skill_4=? "
                   "WHERE model_id=?", changes)
    return {model for *_, model in changes}


def fill_image_fields(db, templates):
    """Complete independently evidenced slots after names and forms have settled."""
    images = research_data.supplement["images"]
    pending = {}
    seen = set()
    for key, model, number, name, star, cost, level, *actual in db.execute("""
            SELECT c.id,c.model_id,c.collection_no,c.name,c.star_id,p.cost,p.em_maxlv,
                   p.skill_1,p.skill_2,p.skill_3,p.skill_4
            FROM characters c JOIN character_parameters p USING(id)
            WHERE c.model_id=p.model_id AND c.collection_no=p.book_no
              AND c.name=p.em_name AND c.star_id=p.star_id"""):
        image = images.get(str(model))
        panel = research_data.panels.get(str(model))
        if panel and panel["stars"] not in (0, star):
            panel = None
        guide = research_data.guides.get(str(number))
        if guide and (guide.get("conflict") or (guide["name"], guide["stars"]) != (name, star)):
            guide = None
        if not (image or panel or guide):
            continue
        if model in seen:
            raise ValueError(f"duplicate image model {model}")
        seen.add(model)
        labels = [None] * 4
        values = {}
        for row in (guide, panel, image):
            if not row:
                continue
            if row.get("noAbility"):
                labels = [""] * 4
            elif row.get("skills") and row["skills"][0] == "" and row is image:
                labels[0] = ""  # Explicit なし, not an unreported slot.
            for i, label in slots(row):
                labels[i] = label.replace(" LV", "LV")
            for field, column, old in (("cost", "cost", cost), ("maxLevel", "em_maxlv", level)):
                if field in row and old == 100 and not (field == "cost" and row.get("estimatedCost")):
                    value = row[field]
                    if type(value) is not int or value <= 0:
                        raise ValueError(f"invalid {field} for model {model}")
                    if old != value:
                        values[column] = value
        if values or any(label is not None for label in labels):
            pending[key] = values, labels, actual

    if not pending:
        return set()
    ids = install_skills(db, ({"skills": labels} for _, labels, _ in pending.values()), add_only=True)
    changed = set()
    for key, (values, labels, actual) in pending.items():
        for i, (old, label) in enumerate(zip(actual, labels), 1):
            if label is not None and old != ids[label] and ((key, i - 1, old) in templates or old == ids[""]):
                values[f"skill_{i}"] = ids[label]
        if values:
            fields = ",".join(f"{column}=?" for column in values)
            db.execute(f"UPDATE character_parameters SET {fields} WHERE id=?", (*values.values(), key))
            changed.add(key)
    return changed


def restore(path, *, commit=False):
    from database.mysql_definitions import seed_data
    rows = character_reference.records()
    seed = seed_data()
    # The skill catalog now includes reviewed abilities. Only slots of unnamed
    # template characters identify generated defaults, never the entire catalog.
    parameters = seed["character_parameters"]
    name = parameters["columns"].index("em_name")
    positions = [parameters["columns"].index(f"skill_{i}") for i in range(1, 5)]
    generated = {row[i] for row in parameters["rows"] if re.fullmatch(r"Character [0-9]+", row[name])
                 for i in positions}
    # A skill used as a template elsewhere may be an editor's choice here.
    templates = {(row[0], pos, row[i]) for row in parameters["rows"]
                 for pos, i in enumerate(positions) if row[i] in generated}
    defaults = {row[0]: row[1] for row in seed["characters"]["rows"]}
    with research_transaction(path) as db:
        pairs = character_reference.shiny_pairs()
        labels = {m: dict(name=title, attribute=attr)
                  for m, _, title, attr, _ in character_reference.portrait_labels()}
        extras = character_reference.extra_portraits()
        relevant = pairs.keys() | character_reference.OTHER_BASES.keys() | character_reference.SAME_FORMS.keys() | labels.keys() | extras.keys()
        current, desired = {}, {}
        for key, model, number, name, star, attr, portrait, book, label, tier in db.execute("""
                SELECT c.id,c.model_id,c.collection_no,c.name,c.star_id,p.em_attribute,
                       p.model_id,p.book_no,p.em_name,p.star_id
                FROM characters c LEFT JOIN character_parameters p USING(id)"""):
            row = rows.get(model)
            if model not in relevant and (not row or not character_reference.reviewed(row)):
                continue
            if (model in current or (model, number, name, star) != (portrait, book, label, tier)
                    or is_costume(key, {"model_id": model})):
                raise ValueError(f"ambiguous or inconsistent model {model}")
            current[model] = key, name, star, attr
            if model in pairs:
                continue
            if model in extras:
                match = extras[model]
                title = match["name"] if re.fullmatch(r"Character [0-9]+", name) else name
                # These portraits start at template star_id=0 and attribute=0.
                rarity = star or match["stars"]
                attribute = attr or "炎氷嵐聖魔".index(match["attribute"])
                desired[model] = title, 0 if rarity == 1 else rarity, attribute
                continue
            if model in labels:
                if re.fullmatch(r"Character [0-9]+", name):
                    match = labels[model]
                    attribute = "炎氷嵐聖魔".index(match["attribute"]) if "attribute" in match else attr
                    rarity = match.get("stars", star)
                    desired[model] = match["name"], 0 if rarity == 1 else rarity, attribute
                continue
            title, stars, attribute = character_reference.base_fields(model)
            known = {defaults.get(key), title}
            if model in character_reference.MISLABELED:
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
            canonical = character_reference.base_fields(base)[0]
            known = {defaults.get(key), pair["previous"], canonical + "＋", canonical + "+"}
            if base in character_reference.SELECTED:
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
        image_changes = fill_image_fields(db, templates)
        skill_changes = fill_shiny_skills(db, pairs, templates)
        records, indexes = definitions.read_connection(db)
        character_definitions.parse(*records, indexes=indexes)
        if commit:
            db.commit()
        else:
            db.rollback()
        return sorted(image_changes | {key for *_, key in changes} | {current[m][0] for m in skill_changes})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=ROOT / "runtime")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with configured(args.runtime) as db:
        changed = restore(db, commit=args.apply)
    print("Applied" if args.apply else "Preview", len(changed), "characters")
