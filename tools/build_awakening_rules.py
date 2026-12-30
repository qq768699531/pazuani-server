"""Compile gameplay unlock levels from research, without opening either database."""

import json
from pathlib import Path
import re

from tools.character_data.character_sources import research_data


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "src/game/awakening_rules.json"


def stages(labels):
    result = {}
    for i, label in enumerate(labels[1:], 1):
        match = re.fullmatch(r"(.+) \[\+(\d+)\]", label)
        if match:
            result[str(i)] = [match[1].replace(" LV", "LV"), int(match[2])]
    return result


def build():
    books, models = {}, {}
    for model, row in {**research_data.panels, **research_data.supplement["images"]}.items():
        if levels := stages(row.get("skills", [])):
            models[model] = levels
    screens = research_data.screens
    for number in research_data.screen_matches:
        if levels := stages(screens[number].get("skills", [])):
            books[number] = levels
    for number, row in research_data.guides.items():
        if not row.get("conflict") and (levels := stages(row.get("skills", []))):
            books[number] = levels
    for number, row in research_data.quest.items():
        levels = {}
        for i, slot in enumerate(row.get("awake", []), 1):
            if slot and "unlock" in slot:
                level = slot.get("level")
                label = slot["name"] + (f"LV{level}" if level is not None else "")
                levels[str(i)] = [label, slot["unlock"]]
        if levels:
            books[number] = levels
    for row in research_data.fc2:
        if not row.get("ambiguous") and (levels := stages(row.get("skills", []))):
            if row.get("superseded"):
                models[str(row["model"])] = levels
            else:
                books[str(row["number"])] = levels
    for model, row, _ in research_data.portrait_evidence():
        if levels := stages(row.get("skills", [])):
            models[str(model)] = levels
    return {"books": books, "models": models}


if __name__ == "__main__":
    rules = build()
    sections = []
    for section, rows in rules.items():
        values = [f'    "{key}": ' + json.dumps(rows[key], ensure_ascii=False, separators=(",", ":"))
                  for key in sorted(rows, key=int)]
        sections.append('  "' + section + '": {\n' + ",\n".join(values) + "\n  }")
    OUTPUT.write_text("{\n" + ",\n".join(sections) + "\n}\n", encoding="utf-8", newline="\n")
