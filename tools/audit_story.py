"""Report missing v63000 story assignments without editing player or definition data."""

import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from game import story_progress
from tools import story_data
from tools.character_data import story_actors


def audit(export, runtime):
    rows, actors = story_data.schedule(runtime / "story_v63000.json")
    assigned = {row[key] for row in rows.values() for key in story_progress.EVENTS if row[key]}
    scripts, speakers, missing, special = set(), set(), [], {}
    windows, missing_names = set(), []
    for path in sorted((export / "xml").glob("Event_*.txt")):
        root = ET.parse(path)
        message = Path(root.findtext("MessageFile"))
        number = int(path.stem.removeprefix("Event_"))
        for kind in ("xml", "txt"):
            bundle = runtime / "resource" / "Event" / kind / f"{kind}_{path.stem}.assetbundle"
            if not bundle.is_file() or not bundle.stat().st_size:
                missing.append(str(bundle))
        text = export / "txt" / path.name
        if not text.is_file() or not text.read_text(encoding="utf-8-sig").strip():
            missing.append(str(text))
        if message.parent.name in ("Tutorial", "Debug"):
            special[number] = str(message)
            continue
        if message.name != path.name:
            raise ValueError(f"unmatched MessageFile in {path}")
        scripts.add(number)
        speakers.update(int(n.text) for n in root.findall("./Element[@Type='0']/ID") if int(n.text) > 0)
        for element in root.findall("./Element"):
            names = {key.get("Frame"): key.findtext("Value")
                     for key in element.findall(".//KeyFrame[@Type='17']/Key")}
            for key in element.findall(".//KeyFrame[@Type='10']/Key"):
                value = int(key.findtext("Value"))
                if value == -1:
                    continue
                windows.add(value)
                if value in (0, 1) and not names.get(key.get("Frame")):
                    missing_names.append((number, key.get("Frame"), value))
    if not scripts:
        raise ValueError("no exported Event scripts found")
    # Window NAME=0/1 is used with explicit NAME_STRING values (e.g. 全員).
    # It is not a CHARA sprite. The saved starter owns the 32000 binding.
    dynamic = speakers & {32000}
    table = story_actors.ACTORS
    missing_ids = (speakers | (windows - {0, 1})) - dynamic - table.keys() - actors.keys()
    portraits = {runtime / f"resource/UI/img_character/texture_char/No_{actor['model_id']}.assetbundle"
                 for key, actor in (table | actors).items() if key in speakers}
    missing.extend(str(p) for p in sorted(portraits) if not p.is_file() or not p.stat().st_size)
    return dict(script_count=len(scripts), special=special, missing_assets=missing,
                unassigned_events=sorted(scripts - assigned), unknown_events=sorted(assigned - scripts),
                missing_actor_ids=sorted(missing_ids), actor_count=len(speakers),
                missing_inline_names=missing_names,
                window_only_ids=sorted(windows - speakers), starter_ids=sorted(dynamic),
                card_actor_count=len(speakers & story_actors.CARDS.keys()),
                special_actor_count=len(speakers & (table.keys() - story_actors.CARDS.keys())),
                captured_actor_count=len(speakers & actors.keys()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="ExportedProject/Assets/Resources/event")
    parser.add_argument("--runtime", type=Path, default=Path("runtime"))
    args = parser.parse_args()
    report = audit(args.export, args.runtime)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(int(any(report[k] for k in ("missing_assets", "unassigned_events", "unknown_events",
                                                "missing_actor_ids", "missing_inline_names"))))
