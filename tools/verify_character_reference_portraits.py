"""Check reviewed cross-version names and artwork offline, without opening a player DB."""
import argparse
import csv
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from resources import preview
from tools.character_data import character_reference
from resources.resource_catalog import load_runtime_catalog


def thumbnail(image):
    return image.convert("RGBA").convert("RGBa").resize((64, 64), Image.Resampling.LANCZOS).convert("RGBA")


def verify(runtime, folder):
    with (folder / "names.csv").open(encoding="utf-8-sig", newline="") as stream:
        names = {r["text_key"]: r["Japanese"] for r in csv.DictReader(stream)}
    with (folder / "textures.csv").open(encoding="utf-8-sig", newline="") as stream:
        textures = {}
        for row in csv.DictReader(stream):
            if row["group"] != "characterimage":
                continue
            if row["path_id"] in textures:
                raise ValueError("ambiguous texture path_id")
            textures[row["path_id"]] = row
    root, catalog = load_runtime_catalog(runtime)
    meta = preview.metadata_path(runtime, root)
    matches = character_reference.extra_portraits()
    for model, row in matches.items():
        if "textKey" in row and names[row["textKey"]] != row["name"]:
            raise ValueError(f"name mismatch for model {model}")
        if "sharedTextKeys" in row:
            shared = {r["ID"] for r in character_reference.records().values() if r["SpImageID"] == str(model)}
            if (shared != set(row["sharedTextKeys"])
                    or [names[key] for key in row["sharedTextKeys"]] != row["nameOptions"]):
                raise ValueError(f"shared portrait mismatch for model {model}")
        texture = textures[row["texturePathId"]]
        data = (folder / texture["file"]).read_bytes()
        if sha256(data).hexdigest() != texture["sha256"]:
            raise ValueError(f"changed texture for model {model}")
        original = preview.character_image(catalog, {"model_id": model}, "portrait", meta)
        with Image.open(BytesIO(original)) as a, Image.open(BytesIO(data)) as b:
            errors = ImageStat.Stat(ImageChops.difference(thumbnail(a), thumbnail(b))).mean
        if (abs(max(errors[:3]) - row["rgbMaxMae"]) > 0.0001
                or abs(errors[3] - row["alphaMae"]) > 0.0001):
            raise ValueError(f"portrait mismatch for model {model}")
    return len(matches)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True, help="directory containing names.csv and textures.csv")
    args = parser.parse_args()
    print("Verified", verify(Path(__file__).resolve().parents[1] / "runtime", args.reference), "portraits")
