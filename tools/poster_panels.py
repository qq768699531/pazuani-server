"""Reconcile reviewed panel layouts with the earlier poster and evolution imports."""
import re

import puzzle_rules
from tools.restore_posters import skill_slots


def reconcile(db, panels, previous, models, blocked, pristine):
    changed = set()
    pending = []
    # The old importer created tiers 4–7 only. Keep existing custom tiers intact.
    if any(panel["stars"] == 3 for panel in panels.values()):
        db.execute("INSERT OR IGNORE INTO stars(star_id,star_level) VALUES (3,3)")
        if db.execute("SELECT star_level FROM stars WHERE star_id=3").fetchone()[0] != 3:
            raise ValueError("star_id 3 is already assigned to a different tier")
    for geo, old in ((18, "クウザンゲキ"), (19, "カイザンゲキ")):
        name, description = puzzle_rules.special_text(geo)
        db.execute("""UPDATE specials SET name=? WHERE id=? AND name=? AND description=?
            AND effect_id IN (SELECT id FROM special_effects WHERE em_geo=?)""",
                   (name, 2000 + geo, old, description, geo))
    specials = {name: key for name, key in db.execute(
        "SELECT name,min(id) FROM specials GROUP BY name HAVING count(*)=1")}
    skills = dict(db.execute("SELECT id,name FROM skills"))
    for raw, panel in panels.items():
        key = models.get(int(raw))
        if key is None or key in blocked:
            continue
        old = previous.get(raw, {})
        info = db.execute("""SELECT c.name,c.star_id,s.name FROM characters c
            JOIN character_parameters p ON c.id=p.id JOIN seed.characters s ON c.id=s.id
            WHERE c.id=? AND c.collection_visible=1 AND c.name=p.em_name
            AND c.model_id=p.model_id AND c.star_id=p.star_id""", (key,)).fetchone()
        if not info:
            continue
        name, stars, original = info
        fresh = (name, stars) == (panel["name"], panel["stars"])
        if not fresh:
            if old:
                if (name, stars) != (old["name"], old["stars"]):
                    continue
            elif key not in pristine or name != original or stars or key != int(raw):
                continue
        def parameters(table):
            cur = db.execute(f"SELECT * FROM {table} WHERE id=?", (key,))
            return dict(zip([d[0] for d in cur.description], cur.fetchone()))

        current = parameters("character_parameters")
        seed = parameters("seed.character_parameters")
        updates = {}
        for field, column in (("maxHp", "em_hpmax"), ("maxAttack", "em_atmax"),
                              ("maxRecovery", "em_remax"), ("cost", "cost")):
            if field not in old and field not in panel:
                continue
            default = seed[column]
            prior = old.get(field, old.get("estimatedCost", default) if field == "cost" else default)
            desired = panel.get(field, default)
            if current[column] != desired and (field in panel or current[column] in (default, prior)):
                updates[column] = desired
        if "special" in panel:
            special = specials.get(panel["special"])
            if special and db.execute("DELETE FROM character_special_overrides WHERE id=?", (key,)).rowcount:
                changed.add(key)
            if special and special != current["special_id"]:
                updates["special_id"] = special
        if not fresh:
            db.execute("UPDATE characters SET name=?, star_id=? WHERE id=?", (panel["name"], panel["stars"], key))
            updates.update(em_name=panel["name"], star_id=panel["stars"])
        if updates:
            assignments = ",".join(column + "=?" for column in updates)
            db.execute(f"UPDATE character_parameters SET {assignments} WHERE id=?", (*updates.values(), key))
            changed.add(key)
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
        if any(current[f"awake_skill_{i}"] != seed[f"awake_skill_{i}"] for i in range(1, len(labels))):
            continue
        pending.append((key, panel))
        changed.add(key)
    skill_slots(db, pending)
    return changed
