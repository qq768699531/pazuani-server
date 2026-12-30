"""Verify Event CHARA bindings. Run from repository root with the backend PYTHONPATH."""

import argparse
import csv
import io
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from tools.character_data import character_reference


def render(source, runtime, edition):
    export = source / "Pazuani-6.3.0/evidence/unity-recovery/unity-export/ExportedProject/Assets/Resources/event/xml"
    master = json.loads((edition / "Database-decrypted/CharaMaster.json").read_text(encoding="utf-8-sig"))
    cards = {row["ID"]: row for row in master}
    with (edition / "names.csv").open(encoding="utf-8-sig", newline="") as stream:
        names = {int(row["text_key"]): row["Japanese"] for row in csv.DictReader(stream) if row["text_key"]}
    roles = {}
    for path in sorted(export.glob("Event_*.txt")):
        for element in ET.parse(path).findall("./Element[@Type='0']"):
            roles.setdefault(int(element.findtext("ID")), set()).add(element.findtext("Text") or "")
    # 32000 resolves to the saved starter. The other scene-only rows have text
    # keys but no CharaMaster records, so they require separate artwork evidence.
    special = {32000, 32001, 32007, 32009, 32010, 32011, 32012, 32013, 32014}
    if len(roles) != 201 or not special <= roles.keys():
        raise ValueError("unexpected v63000 Event role set")
    result = io.StringIO()
    writer = csv.writer(result, lineterminator="\n")
    writer.writerow(("id", "text_key", "name", "model_id", "star_id"))
    for role, labels in sorted(roles.items()):
        # XML roles are zero-based in the character text domain. Validate
        # the complete key, never a book number, a filename or a name match.
        key = (1 << 48) + role + 1
        name = names[key]
        if role in special:
            if key in cards:
                raise ValueError(f"unexpected scene-only card {role}")
            continue
        card = cards[key]
        model, stars = card["ImageID"], card["Rarity"]
        row = character_reference.records()[model]
        if (int(row["ID"]) != key or row["Japanese"] != name or int(row["Rarity"]) != stars
                or not character_reference.reviewed(row)):
            raise ValueError(f"unverified Event role {role}")
        if any(int(n) != stars for label in labels for n in re.findall(r"☆(\d)", label)):
            raise ValueError(f"Event rarity mismatch {role}")
        portrait = runtime / f"resource/UI/img_character/texture_char/No_{model}.assetbundle"
        if not portrait.stat().st_size:
            raise ValueError(f"empty portrait {portrait}")
        writer.writerow((role, key, name, model, stars))
    return result.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("../pazuani-decompile"))
    parser.add_argument("--runtime", type=Path, default=Path("runtime"))
    parser.add_argument("--output", type=Path, help="write generated CSV, otherwise verify the checked-in file")
    parser.add_argument("--reference", type=Path, required=True, help="directory containing Database-decrypted and names.csv")
    args = parser.parse_args()
    data = render(args.source, args.runtime, args.reference)
    if args.output:
        args.output.write_bytes(data.encode("utf-8"))
    elif data != (Path(__file__).with_name("character_data") / "story_actors.csv").read_text(encoding="utf-8"):
        raise SystemExit("story_actors.csv differs from original resources")
