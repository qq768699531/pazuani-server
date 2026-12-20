"""Index the v63000 Unity Event export. Never load serialized CLR objects or player data."""

import argparse
from collections import defaultdict
from difflib import SequenceMatcher
from itertools import combinations
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET


def script(root, path):
    xml = ET.parse(path)
    source = xml.findtext("MessageFile")
    group = Path(source).parent.name
    lines = (root / "txt" / path.name).read_text(encoding="utf-8-sig").splitlines()
    frames = int(xml.findtext("TotalFrame"))
    row = dict(event=int(path.stem.removeprefix("Event_")), frames=frames, lines=len(lines))
    row["actors"] = list(dict.fromkeys(int(key.text) for key in xml.findall("./Element[@Type='0']/ID")
                                       if int(key.text) != -1))
    row["windows"] = list(dict.fromkeys(int(key.text) for key in xml.findall(".//KeyFrame[@Type='10']/Key/Value")
                                        if int(key.text) != -1))
    words = []
    for keyframe in xml.findall(".//KeyFrame"):
        kind = keyframe.get("Type")
        if kind not in ("4", "10"):
            continue
        for key in keyframe.findall("Key"):
            frame, value = int(key.get("Frame")), int(key.findtext("Value"))
            if not 0 <= frame < frames:
                row.setdefault("outside_frames", []).append([int(kind), frame, value])
            elif kind == "4":
                if not 0 <= value < len(lines):
                    raise ValueError(f"{path}: invalid WORD {value}")
                words.append((frame, value))
    words.sort()
    row["words"] = len(words)
    if [v for _, v in words] != list(range(len(lines))):
        row["word_lines"] = [v + 1 for _, v in words]
    if source != f"Assets/Event/{group}/{path.name}":
        row["message_file"] = source
    other = [v.text for v in xml.iter() if v.tag != "MessageFile" and v.text
             and re.search(r"Event_\d{6}", v.text)]
    if other:
        row["xml_mentions"] = other
    binary = root / f"{path.stem}_bin.bytes"
    row["bin"] = binary.is_file()
    if row["bin"]:
        data = binary.read_bytes()
        refs = [ref.decode("ascii") for ref in re.findall(rb"Assets/[\w./]+", data)]
        if refs != [source]:
            row["bin_paths"] = refs
        unmatched = [n for n, line in enumerate(lines, 1) if line.encode("utf-8") not in data]
        if unmatched:
            row["bin_unmatched_lines"] = unmatched
    return group, row, lines


def index(root):
    groups, texts, overlaps = defaultdict(list), {}, []
    for path in sorted((root / "xml").glob("Event_*.txt")):
        group, row, lines = script(root, path)
        groups[group].append(row)
        if group not in ("Debug", "Tutorial"):
            texts[row["event"]] = lines
    if not texts:
        raise ValueError("no regular Event scripts found")
    for left, right in combinations(texts, 2):
        matcher = SequenceMatcher(None, texts[left], texts[right], autojunk=False)
        for a, b, count in matcher.get_matching_blocks():
            if count >= 2:
                overlaps.append(dict(left=[left, a + 1], right=[right, b + 1], lines=count))
    return dict(groups=groups, identical_line_runs=overlaps)


def render(data):
    # One row per line keeps changes reviewable without imposing a playback order.
    def dump(obj):
        return json.dumps(obj, ensure_ascii=False)

    groups = []
    for name, rows in data["groups"].items():
        entries = ",\n".join("      " + dump(row) for row in rows)
        groups.append(f"    {dump(name)}: [\n{entries}\n    ]")
    matches = ",\n".join("    " + dump(row) for row in data["identical_line_runs"])
    return ('{\n  "groups": {\n' + ",\n".join(groups)
            + '\n  },\n  "identical_line_runs": [\n' + matches + "\n  ]\n}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="ExportedProject/Assets/Resources/event")
    parser.add_argument("--check", type=Path, help="Compare against an existing index")
    args = parser.parse_args()
    result = index(args.export)
    if args.check:
        if result != json.loads(args.check.read_text(encoding="utf-8")):
            raise SystemExit("event index differs")
    else:
        print(render(result), end="")
