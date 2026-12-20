"""Report missing v63000 story assignments without editing player or definition data."""

import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import story_progress


def audit(export, runtime):
    rows, actors = story_progress.read(runtime / "story_v63000.json")
    assigned = {row[key] for row in rows.values() for key in story_progress.EVENTS if row[key]}
    scripts, speakers, missing, special = set(), set(), [], {}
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
        for item in root.findall("./Element[@Type='0']/ID") + root.findall(".//KeyFrame[@Type='10']/Key/Value"):
            if int(item.text) > 0:
                speakers.add(int(item.text))
    if not scripts:
        raise ValueError("no exported Event scripts found")
    return dict(script_count=len(scripts), special=special, missing_assets=missing,
                unassigned_events=sorted(scripts - assigned), unknown_events=sorted(assigned - scripts),
                missing_actor_ids=sorted(speakers - actors.keys()), actor_count=len(speakers))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="ExportedProject/Assets/Resources/event")
    parser.add_argument("--runtime", type=Path, default=Path("runtime"))
    args = parser.parse_args()
    report = audit(args.export, args.runtime)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(int(any(report[k] for k in ("missing_assets", "unassigned_events", "unknown_events",
                                                "missing_actor_ids"))))
