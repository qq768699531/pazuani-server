"""Read the shared research document independently of the game databases."""
from dataclasses import fields
import json
from pathlib import Path

from game.domain.character_sources import CharacterSources

SOURCE_PATH = Path(__file__).with_suffix(".json")


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"资料键重复 {key}")
        result[key] = value
    return result


def load_sources(path=SOURCE_PATH):
    sections = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    for field in fields(CharacterSources):
        if not isinstance(sections.get(field.name), field.type):
            raise ValueError(f"武将资料区段缺失或类型错误 {field.name}")
    return CharacterSources(**sections)


research_data = load_sources()
