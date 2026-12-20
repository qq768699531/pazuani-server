"""Reconcile reviewed panel layouts with the earlier poster and evolution imports."""
import re

import puzzle_rules
from database import definition_fields, definitions
from restore_characters import assign_numbers
from tools.restore_posters import fill_poster_descriptions, skill_slots


def no_special(db):
    """Test compatibility for an explicit なし in the special field. No puzzle shape."""
    records, _ = definitions.read_connection(db)
    key = 1 + max(r["id"] for group in records[2:4] for r in group)
    definitions.insert_skill_with_effect(
        db, dict(id=key, kind="special", name="なし", description="", effect_id=key),
        dict(id=key, param=dict.fromkeys(definition_fields.SPECIAL, 0)))
    return key


def _check_growth(updates, current, seed, raw):
    for prefix in ("em_hp", "em_at", "em_re"):
        low, high = prefix + "mini", prefix + "max"
        if low in updates and updates[low] > updates.get(high, current[high]):
            if high in updates or current[high] != seed[high]:
                raise ValueError(f"conflicting growth endpoints for model {raw}")
            updates[high] = updates[low]
    if "em_hpmini" in updates and current["em_hpnow"] in (seed["em_hpnow"], current["em_hpmini"]):
        updates["em_hpnow"] = updates["em_hpmini"]


def _apply_special(db, panel, specials, key, changed, current, updates):
    if "special" in panel:
        if panel["special"] == "なし" and "なし" not in specials:
            if db.execute("SELECT 1 FROM specials WHERE name='なし'").fetchone():
                raise ValueError("ambiguous empty special")
            specials["なし"] = no_special(db)
        special = specials.get(panel["special"])
        if special and db.execute("DELETE FROM character_special_overrides WHERE id=?", (key,)).rowcount:
            changed.add(key)
        if special and special != current["special_id"]:
            updates["special_id"] = special


def reconcile(db, panels, previous, models, pristine):
    changed = set()
    numbers = {}
    pending = []
    # The old importer created tiers 4–7 only. Keep existing custom tiers intact.
    if any(panel["stars"] == 3 for panel in panels.values()):
        db.execute("INSERT OR IGNORE INTO stars(star_id,star_level) VALUES (3,3)")
        if db.execute("SELECT star_level FROM stars WHERE star_id=3").fetchone()[0] != 3:
            raise ValueError("star_id 3 is already assigned to a different tier")
    for geo, old in puzzle_rules.SPECIAL_TEMPLATE_NAMES.items():
        name, description = puzzle_rules.special_text(geo)
        db.execute("""UPDATE specials SET name=? WHERE id=? AND name=? AND description=?
            AND effect_id IN (SELECT id FROM special_effects WHERE em_geo=?)""",
                   (name, 2000 + geo, old, description, geo))
    specials = {name: key for name, key in db.execute(
        "SELECT name,min(id) FROM specials GROUP BY name HAVING count(*)=1")}
    skills = dict(db.execute("SELECT id,name FROM skills"))
    for raw, panel in panels.items():
        key = models.get(int(raw))
        if key is None:
            continue
        old = previous.get(raw, {})
        info = db.execute("""SELECT c.name,c.star_id,s.name FROM characters c
            JOIN character_parameters p ON c.id=p.id JOIN seed.characters s ON c.id=s.id
            WHERE c.id=? AND c.name=p.em_name
            AND c.model_id=p.model_id AND c.star_id=p.star_id""", (key,)).fetchone()
        if not info:
            continue
        name, stars, original = info
        fresh = (name, stars) == (panel["name"], panel["stars"])
        if not fresh and old and (name, stars) != (old["name"], old["stars"]):
            continue
        if not fresh and not old and (key not in pristine or name != original or stars or key != int(raw)):
            continue
        def parameters(table):
            cur = db.execute(f"SELECT * FROM {table} WHERE id=?", (key,))
            return dict(zip([d[0] for d in cur.description], cur.fetchone()))

        current = parameters("character_parameters")
        seed = parameters("seed.character_parameters")
        updates = {}
        if "number" in panel:
            numbers[int(raw)] = panel["number"]
        if "attribute" in panel and (not old or "detailImage" in panel):
            attr = puzzle_rules.ATTRIBUTES.index(panel["attribute"])
            previous_attr = puzzle_rules.ATTRIBUTES.index(old["attribute"]) if "attribute" in old else None
            if current["em_attribute"] in (seed["em_attribute"], previous_attr) and current["em_attribute"] != attr:
                updates["em_attribute"] = attr
        for field, column in (("maxHp", "em_hpmax"), ("maxAttack", "em_atmax"),
                              ("maxRecovery", "em_remax"), ("cost", "cost"), ("maxLevel", "em_maxlv"),
                              ("hp", "em_hpmini"), ("attack", "em_atmini"), ("recovery", "em_remini")):
            if field not in old and field not in panel:
                continue
            default = seed[column]
            prior = old.get(field, old.get("estimatedCost", default) if field == "cost" else default)
            desired = panel.get(field, default)
            if current[column] != desired and (field in panel or current[column] in (default, prior)):
                updates[column] = desired
        # Test compatibility: don't manufacture a growth curve from a Lv1 screenshot.
        _check_growth(updates, current, seed, raw)
        _apply_special(db, panel, specials, key, changed, current, updates)
        if not fresh:
            db.execute("UPDATE characters SET name=?, star_id=? WHERE id=?", (panel["name"], panel["stars"], key))
            updates.update(em_name=panel["name"], star_id=panel["stars"])
        if updates:
            assignments = ",".join(column + "=?" for column in updates)
            db.execute(f"UPDATE character_parameters SET {assignments} WHERE id=?", (*updates.values(), key))
            changed.add(key)
        # Only an explicit absence of abilities can clear all four unchanged template slots.
        if panel.get("noAbility"):
            panel = dict(panel, skills=[""] * 4)
        labels = panel.get("skills", [])
        if not labels:
            continue
        def normalized(values):
            return [re.sub(r" \[\+\d+\]$", "", s).replace(" LV", "LV") for s in values]

        columns = [f"skill_{i+1}" for i in range(len(labels))]
        actual = [skills.get(current[col]) for col in columns]
        if actual == normalized(labels):
            continue
        prior = normalized(old.get("skills", []))
        if any(current[col] != seed[col] and (i >= len(prior) or actual[i] != prior[i])
               for i, col in enumerate(columns)):
            continue
        pending.append((key, panel))
        changed.add(key)
    skill_slots(db, pending)
    fill_poster_descriptions(db)
    if numbers:
        changed.update(models[m] for m in assign_numbers(db, numbers, models))
    return changed
