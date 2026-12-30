"""Replay reviewed group portraits after restore_posters. Inferences are provisional."""
# [同形态和闪光配对](../docs/CHARACTER_VARIANTS.md) 只补缺失资料。同图不能推出图鉴号，也不能覆盖独立定名。
import argparse
from pathlib import Path
from tools.research_db import configured, pristine_characters, research_transaction

from tools.character_data.character_sources import research_data
from game import character_definitions
from database import definitions
from game import puzzle_rules
from tools.restore_posters import skill_slots
from tools.poster_panels import reconcile

ROOT = Path(__file__).resolve().parents[1]


def import_rows(db, data, quests, guides):


    models = {m: key for m, key in db.execute(
        "SELECT model_id,min(id) FROM character_models GROUP BY model_id HAVING count(*)=1")}
    pristine = pristine_characters(db, allow_displaced=True)
    changed = set()
    skills = []

    def put(key, model, name, row):
        star = row.get("stars")
        attr = puzzle_rules.ATTRIBUTES.index(row["attribute"]) if "attribute" in row else None
        db.execute("UPDATE characters SET name=%s,star_id=coalesce(%s,star_id) WHERE id=%s",
                   (name, star, key))
        db.execute("UPDATE character_models SET model_id=%s WHERE id=%s", (model, key))
        db.execute("""UPDATE character_parameters SET
            em_attribute=coalesce(%s,em_attribute),cost=coalesce(%s,cost) WHERE id=%s""",
                   (attr, row.get("estimatedCost"), key))
        models[model] = key
        changed.add(key)
        if "skills" in row:
            skills.append((key, row))

    def current(key):
        return db.execute("""SELECT name,star_id,model_id FROM characters JOIN character_models USING(id) WHERE id=%s""", (key,)).fetchone()

    # Resolve No.4889 before reusing its displaced model for No.4679.
    displaced = {4528: "識者・シャクシャイン", 4530: "忍者・田中新兵衛"}
    for section, source in (("quests", quests), ("guides", guides)):
        for raw in sorted(data[section], key=int, reverse=True):
            number = int(raw)
            model = data[section][raw]
            donor = models.get(model)
            target = db.execute("SELECT id FROM characters WHERE collection_no=%s", (number,)).fetchone()
            if not target or not donor or donor == target[0]:
                continue
            key = target[0]
            a, b = current(key), current(donor)
            if not a or not b or donor not in pristine or b[1] or not b[0].startswith("Character "):
                continue
            name, star, old = a
            if models.get(old) != key or key != old:
                continue
            row = source[raw]
            if section == "quests" and (name, star) != (row["name"], row["stars"]):
                continue
            if section != "quests" and (row.get("conflict") or key not in pristine or star
                                        or name != displaced.get(number, f"Character {key}")):
                continue
            if section == "quests":
                put(key, model, name, {})
            else:
                put(key, model, row["name"], row)
            put(donor, old, displaced.get(number, f"Character {old}"), {})

    for raw, row in data["models"].items():
        model = int(raw)
        key = models.get(model)
        if key is None:
            continue
        info = current(key)
        if not info or info[1] or info[2] != model:
            continue
        if info[0] == row["name"]:
            if row.get("stars"):
                put(key, model, row["name"], {"stars": row["stars"]})
        elif info[0].startswith("Character "):
            put(key, model, row["name"], row)
    # A later reward card can complete a previously matched portrait.
    for raw, card in research_data.post_matches.items():
        if not {"cost", "maxHp", "maxAttack", "maxRecovery", "special", "stars"} <= card.keys():
            continue
        model = card["model"]
        key = models.get(model)
        if key is None or current(key) != (card["name"], card["stars"], model):
            continue
        specials = db.execute("SELECT id FROM specials WHERE name=%s", (card["special"],)).fetchall()
        if len(specials) != 1:
            raise ValueError(f"ambiguous or missing special for No.{raw}")
        desired = (card["cost"], card["maxHp"], card["maxAttack"], card["maxRecovery"], specials[0][0])
        current_stats = db.execute("""SELECT cost,em_hpmax,em_atmax,em_remax,special_id
            FROM character_parameters JOIN character_skills USING(id) JOIN characters USING(id) WHERE id=%s AND collection_no=%s""",
                                   (key, int(raw))).fetchone()
        if current_stats is None:
            continue
        removed = db.execute("DELETE FROM character_special_overrides WHERE id=%s", (key,))
        if tuple(current_stats) != desired or removed.rowcount:
            db.execute("""UPDATE character_parameters JOIN character_skills USING(id) SET cost=%s,em_hpmax=%s,em_atmax=%s,em_remax=%s,
                        special_id=%s WHERE id=%s""", (*desired, key))
            changed.add(key)
    # Pre-panel names only. restore_character_reference applies the final pair fields after FC2.
    variants = research_data.variants
    for raw, row in variants.items():
        target = int(raw)
        source = row["source"]
        key = models.get(target)
        anchor = models.get(source)
        if key not in pristine or anchor is None:
            continue
        original = current(anchor)
        if not original or original[0] != row["name"] or current(key) != (f"Character {target}", 0, target):
            continue
        name = original[0]
        if name.endswith(("＋", "+")):
            name = name[:-1]
        else:
            name += "＋"
        db.execute("UPDATE characters SET name=%s WHERE id=%s", (name, key))
        changed.add(key)
    skill_slots(db, skills)
    previous = {**research_data.posters, **data["models"]}
    changed.update(reconcile(db, research_data.panels, previous, models, pristine))
    records, indexes = definitions.read_connection(db)
    character_definitions.parse(*records, indexes=indexes)
    return sorted(changed)


def restore(paths, commit=False):
    with research_transaction(paths) as db:
        keys = import_rows(db, research_data.supplement,
                           research_data.quest, research_data.guides)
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
