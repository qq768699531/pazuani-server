"""Reviewed ordinary skills. Effect-to-enum assignments are test compatibility data."""

from functools import cache
import json
from pathlib import Path
import re

from database import definitions
import puzzle_rules


DOCS = Path(__file__).resolve().parents[2] / "docs"
FAMILIES = json.loads((DOCS / "skill_types.json").read_text(encoding="utf-8"))
POSTERS = json.loads((DOCS / "character_poster_skills.json").read_text(encoding="utf-8"))
ALIASES = {item["wikiName"]: label for label, item in POSTERS.items() if "wikiName" in item}


@cache
def indexes():
    symbols = {name: value for kind, value, name in definitions.read_client_symbols(definitions.DEFAULT_PATH)
               if kind == "PuzzleSkillType"}
    return {family: symbols[row["type"]] for family, row in FAMILIES.items()}


def poster_text(row):
    return ("（推定）" if row.get("inferred") else "") + row["description"]


def lookup(label):
    """Only strip the level. Qualifiers such as ・陣, ・改 and ・極 can change the type."""
    label = ALIASES.get(label, label)
    name, level = re.fullmatch(r"(.*?)(LV[0-9]+)?", label, re.DOTALL).groups()
    row = FAMILIES.get(name)
    if not row:
        return None, ""
    index = indexes()[name]
    if label in POSTERS:
        return index, poster_text(POSTERS[label])
    if row.get("unverified"):
        # Only retain the existing test mapping for the explicitly listed levels.
        return (index if level in row["levels"] else None), ""
    text = row.get("description") or puzzle_rules.description(index)
    exact = (any((level or "-") in row.get(key, {}) for key in ("fc2", "images", "screens"))
             or row.get("guide") or row.get("famitsu")
             or row.get("post") and (not row.get("levels") or level in row["levels"]))
    return index, text if exact else "（推定）" + text
