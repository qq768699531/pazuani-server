"""Generate local character files; file/model IDs equal character IDs only by user convention."""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "account_service"))

import character_definitions


def resource_model_ids(resource_root):
    """Utility.GetL/SCharaFilePath(model_id) selects these exact large/small texture paths."""
    root = Path(resource_root).resolve(strict=True)
    models = set()
    for parts, prefix in ((("UI", "img_character", "texture_char"), "No_"),
                          (("UI", "img_character_s", "texture_char_s"), "S_No_")):
        directory = root.joinpath(*parts)
        if not directory.is_dir():
            raise FileNotFoundError(f"character texture directory unavailable: {directory}")
        local = set()
        for path in directory.glob("*.assetbundle"):
            match = re.fullmatch(re.escape(prefix) + r"([0-9]+)\.assetbundle", path.name)
            if (match is None or not path.is_file() or path.stat().st_size == 0
                    or not path.resolve(strict=True).is_relative_to(root)):
                raise ValueError(f"invalid character texture resource: {path.name}")
            model_id = int(match[1])
            if (not character_definitions._integer(model_id) or str(model_id) != match[1]
                    or model_id in local):
                raise ValueError(f"invalid or duplicate texture model identifier: {path.name}")
            local.add(model_id)
        models.update(local)
    if not models:
        raise ValueError("no character texture model identifiers")
    return sorted(models)


def _write(documents, output, models=None):
    character_definitions.parse(*documents)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    for name, document in zip(character_definitions.LIBRARY_FILES, documents[2:5]):
        output.joinpath(name).write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    character_dir = output / "characters"
    character_dir.mkdir()
    parameters = {row["id"]: row for row in documents[1]}
    collections = {row["id"]: row for row in documents[5]}
    for row in documents[0]:
        record = {"character": row, "parameters": parameters[row["id"]],
                  "collection": collections[row["id"]]}
        character_dir.joinpath(f"{row['id']}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if models is not None:
        output.joinpath("model_ids.json").write_text(json.dumps(models) + "\n", encoding="ascii")
    return character_definitions.load(output)


def generate(identities_path, output):
    identities = json.loads(Path(identities_path).read_bytes())
    return _write(character_definitions.provisional_records(identities), output)


def generate_resources(resource_root, output):
    models = resource_model_ids(resource_root)
    identities = [{"id": model, "name": f"Character {model}", "model_id": model, "rarity": 0}
                  for model in models]
    return _write(character_definitions.provisional_records(identities), output, models)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--identities", help="JSON list of explicit id, name, model_id and rarity records")
    source.add_argument("--resources", help="Downloaded root containing UI/img_character[_s] texture files")
    parser.add_argument("--output", required=True, help="New directory; existing paths are never overwritten")
    args = parser.parse_args()
    catalog = (generate(args.identities, args.output) if args.identities
               else generate_resources(args.resources, args.output))
    print(f"Generated {len(catalog)} provisional definitions. Set PAZUANI_CHARACTER_CATALOG "
          f"to {Path(args.output).resolve()}. Original roster completeness is unverified.")
