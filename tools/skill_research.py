"""Reviewed ordinary skills. Effect-to-enum assignments are provisional data."""

from functools import cache
import re

from tools.character_data.character_sources import research_data
from database.mysql_definitions import seed_data
from game import puzzle_rules


FAMILIES = research_data.skill_types
POSTERS = research_data.poster_skills
ALIASES = {item["wikiName"]: label for label, item in POSTERS.items() if "wikiName" in item}


@cache
def indexes():
    symbols = {name: value for kind, value, name in seed_data()["client_symbols"]["rows"]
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
