"""Materialize editable local definitions from an explicit identity list, never asset names."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "account_service"))

import character_definitions


def generate(identities_path, output):
    source = Path(identities_path).read_bytes()
    identities = json.loads(source)
    documents = character_definitions.provisional_records(identities)
    provenance = {
        "scope": "Caller-supplied identity list only; NOT a verified complete original roster.",
        "identity_source": Path(identities_path).name,
        "identity_source_sha256": hashlib.sha256(source).hexdigest(),
        "observed_identities": [{"id": row["id"], "model_id": row["model_id"]} for row in identities],
        "provisional_fields": (
            "User-authorized local stats, stars, book/collection ordering, awakening, "
            "skill and effect associations. Skill/effect IDs are local, NOT original IDs."
        ),
    }
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    for name, document in zip((*character_definitions.CATALOG_FILES, "provenance.json"),
                              (*documents, provenance)):
        output.joinpath(name).write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return character_definitions.load(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--identities", required=True,
                        help="JSON list of explicit id, name, model_id and rarity records")
    parser.add_argument("--output", required=True, help="New directory; existing paths are never overwritten")
    args = parser.parse_args()
    catalog = generate(args.identities, args.output)
    print(f"Generated {len(catalog)} provisional definitions. Set PAZUANI_CHARACTER_CATALOG "
          f"to {Path(args.output).resolve()}. Original roster completeness is unverified.")
