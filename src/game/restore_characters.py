"""Apply researched records to matching v8 definitions regardless of ownership."""
import argparse
from copy import deepcopy
from collections import Counter
from contextlib import closing
from pathlib import Path
import sqlite3

from game.character_sources import research_data
from game import character_definitions
from game import character_growth
from database import core, definition_fields, definitions
from database.paths import DatabasePaths
from game import puzzle_rules
from game import skill_research

ROOT = Path(__file__).resolve().parents[2]


COLORS = dict(zip(puzzle_rules.ATTRIBUTES, ("red", "blue", "green", "yellow", "purple")))


# Provisional fit requested for missing multipliers only. These are not original rates.
# The two reported LV3 modifiers are +/-15%. Apply 5 percentage points per level.
SCALAR_RATES = {
    "戦術の達人": (4, "leaderat"), "戦略の達人": (5, "leaderdf"),
    "交渉の達人": (6, "friendat"), "訓練の達人": (8, "dropitem"),
    "商売の達人": (9, "dropbox"), "密偵の達人": (12, "bossget"),
    "武者修行": (20, "cf"),
}


def estimated_rate(skill):
    level = skill.get("level")
    name = skill["name"]
    if type(level) is not int or level not in range(1, 6):
        return None
    if name not in SCALAR_RATES and not name.endswith(("の休息", "の召喚", "の円陣")):
        return None
    direction = -1 if name.endswith("の休息") or name == "戦略の達人" else 1
    return (100 + direction * 5 * level) / 100


def skill_name(skill):
    level = skill.get("level")
    return skill["name"] if level is None else f'{skill["name"]}LV{level}'


def skill_effect(skill):
    level = skill.get("level")
    if (skill["name"] == "戦術の達人" and "leaderBonus" not in skill
            and type(level) is int and 1 <= level <= 5):
        skill = dict(skill, leaderBonus=(10, 15, 20, 25, 30)[level - 1])  # FC2 能力一覧
    values = puzzle_rules.encode_generated_rates(skill_ratios(skill))
    if not values["em_cnattypeid"]:
        index, _ = skill_research.lookup(skill_name(skill))
        if index is not None:
            values["em_cnattypeid"] = index + 1
    return values


def skill_ratios(skill):
    """Build one level from documented ratios and explicitly requested estimates."""
    effect = dict.fromkeys(definition_fields.SKILL, 0)
    # Resolve type-only records after rate encoding to keep unknown parameters untouched.
    name = skill["name"]
    estimate = estimated_rate(skill)
    level = skill.get("level")
    # Guide 0.30 (召休). Some poster and FC2 entries have only a name and level.
    # Apply the same provisional estimate as for explicit, unmeasured colors.
    block_rate = name.endswith(("の休息", "の召喚"))
    targets = name.split("の")[0].replace("・", "")
    if block_rate and not skill.get("rates") and estimate is not None and targets and set(targets) <= {*COLORS, "命"}:
        skill = dict(skill, rates=dict.fromkeys(targets, estimate))
    # FC2 能力一覧 lists these levels individually.
    if type(level) is int and 1 <= level <= 5:
        if name == "交渉の達人":
            estimate = 1 + (10, 20, 30, 40, 50)[level - 1] / 100
        elif name == "斥候の達人" and level <= 3:
            effect.update(em_cnattypeid=12, em_cnat_countup=level)
            return effect
    if name == "鋼鉄の槍" and level in (1, 2, 3, 4):
        # FC2 能力一覧. Provisional all-color DAMAGE_UP encoding.
        effect["em_cnattypeid"] = 1
        for color in COLORS.values():
            effect["em_cnat_" + color] = (105, 107, 110, 112)[level - 1] / 100
    elif name in SCALAR_RATES and estimate is not None:
        index, field = SCALAR_RATES[name]
        effect.update(em_cnattypeid=index + 1)
        if "leaderBonus" in skill:
            if field != "leaderat" or type(skill["leaderBonus"]) is not int:
                raise ValueError("invalid reported leader attack bonus")
            estimate = (100 + skill["leaderBonus"]) / 100
        effect["em_cnat_" + field] = estimate
    elif name == "斥候の達人" and skill.get("turns") in (1, 2):
        effect.update(em_cnattypeid=12, em_cnat_countup=skill["turns"])
    elif "steps" in skill and name == "ウォークプラス":
        effect.update(em_cnattypeid=109, em_cnat_ci=skill["steps"])
    elif skill.get("immune"):
        effect["em_cnattypeid"] = {"ポイズンプロテクション": 111, "マグマプロテクション": 112}[name]
    elif name.startswith("属性特攻・") and level in (2, 3, 4) and name[5:] in COLORS:
        # FC2 five attribute reviews. Index 38 and client color ratios are provisional.
        effect["em_cnattypeid"] = 39
        for attr, field in COLORS.items():
            effect["em_cnat_" + field] = {2: 1.5, 3: 1.75, 4: 2.0}[level] if attr == name[5:] else 1.0
    elif skill.get("rates"):
        rates = {key: estimate if value is None else value for key, value in skill["rates"].items()}
        if (block_rate or name.endswith("の円陣")) and set(targets) != rates.keys():
            raise ValueError("incomplete target attributes")
        if None in rates.values():
            return effect
        if name.endswith("の休息"):
            index = 14
        elif name.endswith("の円陣"):
            index = 30
        elif name.endswith("の召喚"):
            index = 3
        else:
            index = {"火の刀": 0, "水の刀": 0, "風の刀": 0, "光の刀": 0, "闇の刀": 0}.get(name)
            if name.endswith("の旗印") and name[:-3] in COLORS:
                index = 1
        if index is None:
            return effect
        if any(type(value) not in (int, float) or not 0 <= value < float("inf") for value in rates.values()):
            raise ValueError("invalid attribute multiplier")
        if block_rate:
            # FallInit (0x5290B4, 0x5293E8) reads pink as integer percentage points.
            # Summon adds to the base weight, rest retains a fraction of it.
            pink = rates.pop("命", 1.0)
            if (index == 3 and pink < 1) or (index == 14 and pink > 1):
                raise ValueError("invalid recovery block multiplier")
            effect["em_cnat_pink"] = round(100 * (pink - 1 if index == 3 else pink))
        if not rates.keys() <= COLORS.keys():
            raise ValueError("unknown target attribute")
        effect["em_cnattypeid"] = index + 1
        for attr, field in COLORS.items():
            effect["em_cnat_" + field] = rates.get(attr, 1.0)
    return effect


def _quest_description(skill, descriptions):
    name = skill["name"]
    description = descriptions.get(name.split("・")[0], "")
    if skill.get("rates"):
        action = "体力を上げる。" if name.endswith("の円陣") else "ブロックの出現率を上げる。"
        description = "・".join(skill["rates"]) + "属性の" + action
    if skill.get("strength"):
        description += f'（{skill["strength"]}）'
    return description


def quest_skills(rows, known):
    """Share researched level definitions across sources, including skills with unknown rates."""
    descriptions = {
        "エンカウントダウン": "敵との遭遇率を下げる。", "エンカウントアップ": "敵との遭遇率を上げる。",
        "エンカウントクローズ": "敵との遭遇率を大幅に下げる。",
        "ウォータームーブ": "水上を移動できる。", "ガーディアンキラー": "イベントボスへの攻撃力を上げる。",
        "マグマプロテクション": "溶岩のダメージを軽減する。", "ポイズンプロテクション": "毒のダメージを軽減する。",
        "アンロック": "対応する鍵を消費しないことがある。", "ブースト": "対象アイテムの獲得量を増やす。",
    }
    for row in rows.values():
        for skill in [row["skill"], *row["awake"]]:
            if not skill:
                continue
            if skill_name(skill) in known:
                yield known[skill_name(skill)]
            elif skill["name"].endswith("の休息") and "rates" in skill:
                targets = "・".join(skill["rates"])
                yield {**skill, "description": f"{targets}属性のブロックの出現率を下げる。"}
            elif "steps" in skill or skill.get("immune"):
                description = (f'闘志で歩数を補うときに{skill["steps"]}歩追加する。' if "steps" in skill
                               else puzzle_rules.description(skill_effect(skill)["em_cnattypeid"] - 1))
                yield {**skill, "description": description}
            else:
                description = _quest_description(skill, descriptions)
                yield {**skill, "description": description}


def prior_leader_fit(skill):
    # Only the prior generated estimate can be replaced by a measured bonus.
    return skill_ratios({k: v for k, v in skill.items() if k != "leaderBonus"})


def correct_generated_rates(db, records, entries):
    """Match the entire previous generated row, including its text. Never convert custom fields."""
    originals = {(skill_name(s), skill_text(s)): skill_ratios(s) for s in entries}
    prior = {(skill_name(s), skill_text(s)): prior_leader_fit(s) for s in entries if "leaderBonus" in s}
    for index in (0, 1, 3, 4, 5, 6):
        key = (puzzle_rules.SKILL_NAMES[index], puzzle_rules.description(index))
        originals[key] = puzzle_rules.preset_ratios(index)
    effects = {row["id"]: row["param"] for row in records[3]}
    changed = []
    for record in records[2]:
        key = (record["name"], record["description"])
        original = originals.get(key)
        if record["kind"] != "skill" or original is None:
            continue
        actual = effects[record["effect_id"]]
        if actual != original and (key not in prior or actual != prior[key]):
            continue
        values = puzzle_rules.encode_generated_rates(original)
        if values != original:
            _write_effect(db, record["effect_id"], values)
            changed.append(record["name"])
    return changed


def _write_effect(db, identifier, values):
    fields = definition_fields.SKILL
    columns = ", ".join(field + "=?" for field in fields)
    db.execute(f"UPDATE skill_effects SET {columns} WHERE id=?",
               (*definition_fields.values(fields, values), identifier))


def restore_skill_types(db, records, entries):
    """Reconcile reviewed text-only skills without changing per-level parameters."""
    generated = {skill_name(s): skill_text(s) for s in entries}
    effects = {row["id"]: row["param"] for row in records[3] if row["kind"] == "skill"}
    skills = [s for s in records[2] if s["kind"] == "skill" and s["name"]]
    counts = Counter(s["name"] for s in skills)
    uses = Counter(s["effect_id"] for s in records[2] if s["kind"] == "skill")
    changed = []
    for skill in skills:
        label = skill["name"]
        index, text = skill_research.lookup(label)
        if index is None or counts[label] != 1 or uses[skill["effect_id"]] != 1:
            continue
        effect_id = skill["effect_id"]
        effect = effects[effect_id]
        wire = effect["em_cnattypeid"]
        if wire not in range(len(puzzle_rules.SKILL_NAMES) + 1):
            continue
        if any(value for key, value in effect.items() if key != "em_cnattypeid"):
            continue
        description = skill["description"]
        preset = puzzle_rules.description(wire - 1) if wire else ""
        if description not in ("", text, generated.get(label), preset, puzzle_rules.description(index)):
            continue
        change_type = wire != index + 1
        change_text = text and description != text and (not description or change_type and description == preset)
        if change_type:
            db.execute("UPDATE skill_effects SET em_cnattypeid=? WHERE id=?", (index + 1, effect_id))
        if change_text:
            db.execute("UPDATE skills SET description=? WHERE id=?", (text, skill["id"]))
        if change_type or change_text:
            changed.append(label)
    return changed


def fill_missing_rates(db, records, entries):
    """Fill only inactive rates for records with their original generated text."""
    effects = {row["id"]: row["param"] for row in records[3]}
    entries = [skill for skill in entries if estimated_rate(skill) is not None]
    expected = {skill_name(skill): skill for skill in entries}
    changed = []
    for record in records[2]:
        skill = expected.get(record["name"])
        if record["kind"] != "skill" or not skill or any(effects[record["effect_id"]].values()):
            continue
        if record["description"] != skill_text(skill):
            continue
        values = skill_effect(skill)
        if not values["em_cnattypeid"]:
            continue
        _write_effect(db, record["effect_id"], values)
        changed.append(record["name"])
    return changed


def skill_text(skill):
    if not skill["description"]:
        return skill_research.lookup(skill_name(skill))[1]
    return skill["description"] + (f'（{skill["grade"]}）' if "grade" in skill else "")


def add_skills(db, records, entries):
    next_id = 1 + max(item["id"] for group in records[2:4] for item in group)
    effects = {entry["id"]: entry["param"] for entry in records[3]}
    existing = {entry["name"]: entry for entry in records[2] if entry["kind"] == "skill"}
    assigned = {}
    for skill in entries:
        name = skill_name(skill)
        text = skill_text(skill)
        effect = skill_effect(skill)
        if name in existing:
            record = existing[name]
            # Require the full old generated effect, matching text and a single skill definition.
            identifier = record["effect_id"]
            inactive = name == "斥候の達人LV1" and not any(effects[identifier].values())
            fitted = ("leaderBonus" in skill and effects[identifier] != effect
                      and effects[identifier] == puzzle_rules.encode_generated_rates(prior_leader_fit(skill)))
            if ((inactive or fitted) and record["description"] == text
                    and sum(item["effect_id"] == identifier for item in existing.values()) == 1):
                _write_effect(db, identifier, effect)
                effects[identifier] = effect
            if (record["description"], effects[record["effect_id"]]) != (text, effect):
                raise ValueError(f"conflicting level definition: {name}")
        else:
            record = dict(id=next_id, effect_id=next_id, name=name, description=text)
            definitions.insert_skill_with_effect(db, record, dict(id=next_id, param=effect))
            existing[name] = record
            effects[next_id] = effect
            next_id += 1
        assigned[name] = record["id"]
    return assigned


def _apply_artwork_stats(db, entry, target):
    special = db.execute("SELECT id FROM specials WHERE name=?", (entry["special"],)).fetchall()
    special_id = special[0][0] if len(special) == 1 else None
    if special_id is not None:
        db.execute("DELETE FROM character_special_overrides WHERE id=?", (target,))
    db.execute("""UPDATE character_parameters SET cost=?, em_hpmax=?, em_atmax=?, em_remax=?,
                  special_id=coalesce(?,special_id) WHERE id=?""",
               (entry["cost"], entry["maxHp"], entry["maxAttack"], entry["maxRecovery"],
                special_id, target))


def apply_artwork(db, eligible, approved, quest):
    """Provisional artwork associations. Preserve collection numbers and player state."""
    candidates = {model: key for model, key, _ in eligible}
    cards = research_data.post_matches
    for number, card in cards.items():
        if not {"cost", "maxHp", "maxAttack", "maxRecovery", "special", "stars"} <= card.keys():
            continue
        original = quest[number]
        if (original["name"].replace("・", "") != card["name"].replace("・", "")
                or original["stars"] != card["stars"]):
            raise ValueError(f"card mismatch for No.{number}")
        approved[str(card["model"])] = dict(card, name=original["name"], collectionNo=int(number),
                                             attribute=original["attribute"].replace("火", "炎"))
    owners = {}
    for model, count in db.execute("SELECT model_id, count(*) FROM characters GROUP BY model_id"):
        owners[model] = count
    changed = []
    for raw, entry in approved.items():
        model = int(raw)
        key = candidates.get(model)
        if key is None or owners.get(model) != 1:
            continue
        name = entry["name"]
        attr = puzzle_rules.ATTRIBUTES.index(entry["attribute"]) if "attribute" in entry else None
        placeholder = f"Character {model}"
        if not db.execute("""SELECT 1 FROM characters c JOIN character_parameters p ON c.id=p.id
                             WHERE c.id=? AND c.name=? AND p.em_name=c.name AND c.model_id=?
                               AND c.star_id=0""",
                          (key, placeholder, model)).fetchone():
            continue
        existing = db.execute("SELECT id, model_id, collection_no FROM characters WHERE name=?", (name,)).fetchall()
        if "collectionNo" in entry:
            # Correct only the original quest import. Keep both templates and their independent No.
            if len(existing) != 1 or existing[0][2] != entry["collectionNo"]:
                continue
            target, old, _ = existing[0]
            if owners[old] != 1 or str(old) in approved:
                continue
            if not db.execute("""SELECT 1 FROM characters c JOIN character_parameters p ON p.id=c.id
                    JOIN seed.characters s ON s.id=c.id AND s.model_id=c.model_id
                    WHERE c.id=? AND c.star_id=? AND p.em_attribute=?""",
                              (target, quest[str(entry["collectionNo"])]["stars"], attr)).fetchone():
                continue
            if "cost" in entry:
                _apply_artwork_stats(db, entry, target)
            for identifier, new_model in ((target, model), (key, old)):
                db.execute("UPDATE characters SET model_id=? WHERE id=?", (new_model, identifier))
                db.execute("UPDATE character_parameters SET model_id=? WHERE id=?", (new_model, identifier))
        elif not existing:
            db.execute("UPDATE characters SET name=? WHERE id=?", (name, key))
            db.execute("""UPDATE character_parameters SET em_name=?, em_attribute=coalesce(?,em_attribute)
                          WHERE id=?""", (name, attr, key))
        else:
            continue
        changed.append(model)
    return changed


def assign_numbers(db, targets, candidates, reserved=(), inferred=None, unnumbered=()):
    """Use explicit book numbers, preserving both character IDs and model IDs."""
    if len(set(targets.values())) != len(targets):
        raise ValueError("duplicate collection number")
    by_model = {}
    owners = {}
    for key, model, no, name, stars, book, original in db.execute("""
            SELECT c.id,c.model_id,c.collection_no,c.name,c.star_id,p.book_no,s.collection_no
            FROM characters c JOIN character_parameters p ON c.id=p.id
            LEFT JOIN seed.characters s ON s.id=c.id AND s.model_id=c.model_id"""):
        owners[no] = model
        by_model[model] = key, no, name, stars, book, original
    pending = {}
    for model, number in targets.items():
        key, current, _, _, book, _ = by_model[model]
        if candidates.get(model) != key or current != book:
            raise ValueError(f"inconsistent model {model}")
        if number != current:
            pending[model] = number
    # Resolve all explicit links before allocating anonymous placeholders.
    # Only known unnumbered records may retain imported stats when displaced.
    incoming = set(pending.values())
    displaced = {owners[n] for n in incoming if n in owners} - pending.keys()
    columns = ",".join(r[1] for r in db.execute("PRAGMA table_info(character_parameters)")
                       if r[1] not in ("book_no", "em_name", "star_id"))
    for model in displaced:
        key, current, name, stars, book, original = by_model[model]
        # A title from the seed, a poster or a paired form has no priority
        # over a printed No. Keep that title and every other field on its model.
        seed = db.execute("SELECT name,star_id FROM seed.characters WHERE id=?", (key,)).fetchone()
        expected = (inferred or {}).get(model)
        if (model in reserved or candidates.get(model) != key or original is None
                or book != current
                or db.execute("SELECT 1 FROM character_special_overrides WHERE id=?", (key,)).fetchone()
                or (model not in unnumbered and (
                    (name, stars) not in (seed, expected)
                    or db.execute(f"""SELECT {columns} FROM character_parameters WHERE id=?
                                      EXCEPT SELECT {columns} FROM seed.character_parameters WHERE id=?""",
                                  (key, key)).fetchone()))):
            raise ValueError(f"conflicting character for collection No.{current}")
    free = {by_model[m][1] for m in pending} - incoming
    # Keep simple swaps local to their two rows. Never follow a chain of
    # unrelated claims into a third model's book entry.
    for model, number in targets.items():
        displaced_model = owners.get(number)
        vacated = by_model[model][1]
        if displaced_model in displaced and vacated in free:
            pending[displaced_model] = vacated
            free.remove(vacated)
    for model in sorted(displaced - pending.keys(), key=lambda m: by_model[m][-1]):
        original = by_model[model][-1]
        if original in free:
            pending[model] = original
            free.remove(original)
    # Provisional only. Unidentified rows have no verified book number.
    remaining = sorted(displaced - pending.keys(), key=lambda m: by_model[m][-1])
    pending.update(zip(remaining, sorted(free)))
    assignments = [(number, candidates[model]) for model, number in pending.items()]
    db.executemany("UPDATE characters SET collection_no=-id-1 WHERE id=?", [(key,) for _, key in assignments])
    db.executemany("UPDATE characters SET collection_no=? WHERE id=?", assignments)
    db.executemany("UPDATE character_parameters SET book_no=? WHERE id=?", assignments)
    return set(pending)


def restore_collection_numbers(db, rows, candidates, screens, fc2):
    # The collaboration and awakening materials occupy one chain of book numbers.
    targets = {r["model"]: r["number"] for r in fc2 if "model" in r and r["number"] and 732 <= r["number"] <= 742}
    targets.update({int(m): row["number"] for m, row in screens.items() if "number" in row})
    return assign_numbers(db, {m: n for m, n in targets.items() if m in candidates},
                          candidates, set(map(int, rows)))


def _restore_special(db, row, attribute, model, identifier):
    geo = row["geo"]
    if puzzle_rules.special_text(geo, attribute) != (row["special"], row["specialText"]):
        raise ValueError(f"special mismatch for {model}")
    special = db.execute("""
        SELECT s.id FROM specials s JOIN special_effects e ON e.id=s.effect_id
        WHERE e.em_geo=? AND s.name=? AND s.description=? ORDER BY s.id LIMIT 1
    """, (geo, *puzzle_rules.special_text(geo))).fetchone()
    if not special:
        raise ValueError(f"missing default special for {model}")
    special_id = special[0]
    db.execute("DELETE FROM character_special_overrides WHERE id=?", (identifier,))
    return special_id


def restore(paths, *, commit=False, rates_only=False, correct_rates=False, types_only=False, artwork=False):
    rows = deepcopy(research_data.famitsu)
    quest = research_data.quest
    known = {skill_name(row["skill"]): row["skill"] for row in rows.values() if row.get("skill")}
    levels = list(quest_skills(quest, known))
    if paths.definitions.samefile(definitions.DEFAULT_PATH):
        raise ValueError("cannot change the bootstrap database")
    changed = []
    with core.connect(paths.definitions.as_uri() + '?mode=rw') as db:
        db.execute("ATTACH DATABASE ? AS seed", (definitions.DEFAULT_PATH.as_uri() + "?mode=ro",))
        db.execute("BEGIN IMMEDIATE")
        if rates_only or correct_rates or types_only:
            records, _ = definitions.read_connection(db)
            entries = [*known.values(), *levels]
            if correct_rates:
                changed = correct_generated_rates(db, records, entries)
            elif types_only:
                changed = restore_skill_types(db, records, entries)
            else:
                changed = fill_missing_rates(db, records, entries)
            updated, indexes = definitions.read_connection(db)
            character_definitions.parse(*updated, indexes=indexes)
            if commit:
                db.commit()
            return changed
        # Match original identities even after edits or reviewed artwork exchanges.
        eligible = list(db.execute("""
            SELECT c.model_id, c.id, c.collection_no FROM characters c
            JOIN seed.characters s ON s.id=c.id
            JOIN character_parameters p ON p.id=c.id AND p.model_id=c.model_id
            ORDER BY c.id
        """))
        if artwork:
            approved = research_data.atlas.copy()
            changed = apply_artwork(db, eligible, approved, quest)
            updated, indexes = definitions.read_connection(db)
            character_definitions.parse(*updated, indexes=indexes)
            if commit:
                db.commit()
            else:
                db.rollback()
            return changed
        candidates = {}
        for model, identifier, _ in eligible:
            if model in candidates:
                raise ValueError(f"ambiguous model {model}")
            candidates[model] = identifier
        # Quest No. is the collection number. Keep the independent artwork and character IDs.
        for model, _, number in eligible:
            if str(number) not in quest:
                continue
            if str(model) in rows:
                raise ValueError(f"conflicting sources for collection No.{number}")
            rows[str(model)] = quest[str(number)]
        records, _ = definitions.read_connection(db)
        screens = research_data.kemodrive
        for model, screen in screens.items():
            # Preserve richer reports (notably model 180's Cost and special).
            existing = rows.setdefault(model, screen)
            if any(existing[field] != screen[field] for field in ("name", "stars", "attribute")):
                raise ValueError(f"conflicting portrait reports for model {model}")
        fc2 = research_data.fc2
        wiki = {r["model"]: r for r in fc2 if "model" in r and not r.get("ambiguous")}
        renumbered = restore_collection_numbers(db, rows, candidates, screens, fc2)
        changed.extend(sorted(renumbered))
        pending = [row for key, row in rows.items() if int(key) in candidates]
        if not pending:
            db.rollback()
            return []
        empty = dict(name="", level=None, description="")
        ordinary = [row["skill"] for row in pending if row.get("skill") and "awake" not in row]
        skills = add_skills(db, records, [*ordinary, *levels, empty])

        def snapshot(identifier):
            return db.execute("""SELECT c.name, c.star_id, p.*, o.id
                FROM characters c JOIN character_parameters p ON p.id=c.id
                LEFT JOIN character_special_overrides o ON o.id=c.id WHERE c.id=?""",
                              (identifier,)).fetchone()

        for key, row in rows.items():
            model = int(key)
            if model not in candidates:
                continue
            identifier = candidates[model]
            before = snapshot(identifier)
            attribute = puzzle_rules.ATTRIBUTES.index(row["attribute"].replace("火", "炎"))
            special_id = None
            if "geo" in row:
                special_id = _restore_special(db, row, attribute, model, identifier)
            # A reported skill set replaces placeholder abilities in all four slots.
            slots = (None,) * 4
            if row.get("skill"):
                awake = row.get("awake", [None] * 3)
                slots = tuple(skills[skill_name(item) if item else ""] for item in [row["skill"], *awake])
            db.execute("UPDATE characters SET name=?, star_id=coalesce(?,star_id) WHERE id=?",
                       (row["name"], row["stars"], identifier))
            db.execute("""
                UPDATE character_parameters SET em_name=?, star_id=coalesce(?,star_id),
                    em_attribute=?, cost=coalesce(?,cost), em_maxlv=coalesce(?,em_maxlv),
                    em_hpmini=coalesce(?,em_hpmini), em_hpnow=coalesce(?,em_hpnow),
                    em_atmini=coalesce(?,em_atmini), em_remini=coalesce(?,em_remini),
                    em_hpmax=coalesce(?,em_hpmax), em_atmax=coalesce(?,em_atmax), em_remax=coalesce(?,em_remax),
                    skill_1=coalesce(?,skill_1), skill_2=coalesce(?,skill_2),
                    skill_3=coalesce(?,skill_3), skill_4=coalesce(?,skill_4),
                    special_id=coalesce(?,special_id) WHERE id=?
            """, (row["name"], row["stars"], attribute, row.get("cost"), row.get("maxLevel"),
                  row.get("hp"), row.get("hp"), row.get("attack"), row.get("recovery"),
                  row.get("maxHp"), row.get("maxAttack"),
                  row.get("maxRecovery"), *slots, special_id, identifier))
            character_growth.complete_maxima(db, identifier, model, row, wiki)
            if model not in renumbered and snapshot(identifier) != before:
                changed.append(model)
        updated, indexes = definitions.read_connection(db)
        character_definitions.parse(*updated, indexes=indexes)
        if commit:
            db.commit()
        else:
            db.rollback()
    return changed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--artwork", action="store_true", help="apply reviewed X artwork associations only")
    mode.add_argument("--correct-rates", action="store_true", help="encode older generated rates in client units")
    mode.add_argument("--types-only", action="store_true", help="reconcile reviewed types on unmodified text-only skills")
    mode.add_argument("--rates-only", action="store_true", help="fill inactive researched multipliers")
    parser.add_argument("--runtime", type=Path, default=ROOT / "runtime")
    args = parser.parse_args()
    paths = DatabasePaths(args.runtime / "users.sqlite", args.runtime / "definitions.sqlite")
    if args.apply:
        import tempfile
        with tempfile.NamedTemporaryFile(dir=args.runtime, suffix=".bak", prefix="definitions.research.",
                                         delete=False) as backup:
            print("Backup", backup.name)
        with (closing(sqlite3.connect(paths.definitions.as_uri() + "?mode=ro", uri=True)) as db,
              closing(sqlite3.connect(backup.name)) as output):
            db.backup(output)
    models = restore(paths, commit=args.apply, rates_only=args.rates_only, correct_rates=args.correct_rates,
                     types_only=args.types_only, artwork=args.artwork)
    print("Applied" if args.apply else "Preview", len(models), models)
