"""Copy registered preview assets into a new, separately distributed directory."""

import argparse
import hashlib
import re
import shutil
from pathlib import Path


PATTERN = re.compile(
    r"UI/(?:img_character/texture_char/No_|img_character_s/texture_char_s/S_No_)[0-9]+",
    re.ASCII,
)
VERIFIED = {
    "global-metadata.dat": "04c18b7abdcef29b0a999846ad3b9e291e5d21cf017a21364c2de1fbd7c5e586",
    "GameObject/UI_common_2.prefab": "e92b7d296dde170e41118c03e249db22d527780530668fc04262ded7dbcef0cd",
    "Texture2D/UI_common_2.png": "fcba7ed4b8880209fa7cc351d5316d59c903e1fbd2fb17704a9d9955453a55e6",
}


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def copy_assets(resource_root, lists, metadata, unity_root, destination):
    root = Path(resource_root).resolve(strict=True)
    unity = Path(unity_root).resolve(strict=True)
    destination = Path(destination).absolute()
    if destination.exists():
        raise FileExistsError("destination already exists; no files were overwritten")
    names = set()
    for path in lists:
        for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
            fields = line.split(",")
            if len(fields) >= 3 and fields[2] == "1" and PATTERN.fullmatch(fields[1]):
                names.add(fields[1])
    sources = {}
    missing = []
    for name in sorted(names):
        source = root.joinpath(*name.split("/")).with_suffix(".assetbundle")
        if not source.is_file():
            missing.append(name)
            continue
        source = source.resolve(strict=True)
        if not source.is_relative_to(root):
            raise ValueError("registered asset resolves outside resource root")
        sources[f"{name}.assetbundle"] = source
    if not sources:
        raise ValueError("no registered preview bundles found")
    extra = {"global-metadata.dat": Path(metadata).resolve(strict=True)}
    for name in ("GameObject/UI_common_2.prefab", "Texture2D/UI_common_2.png"):
        source = (unity / name).resolve(strict=True)
        if not source.is_relative_to(unity):
            raise ValueError("icon source resolves outside Unity assets root")
        extra[name] = source
    for name, source in extra.items():
        if digest(source) != VERIFIED[name]:
            raise ValueError(f"{name} does not match the verified original")
    sources.update(extra)
    destination.mkdir(parents=True, exist_ok=False)
    for name, source in sources.items():
        target = destination.joinpath(*name.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        with source.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
        if digest(source) != digest(target):
            raise OSError(f"copy verification failed: {name}")
    manifest = destination / "registered.txt"
    with manifest.open("x", encoding="ascii", newline="\n") as output:
        output.writelines(f"{name}\n" for name in sorted(sources) if name.endswith(".assetbundle"))
    print(f"Copied and verified {len(sources) - len(extra)} bundles and {len(extra)} supporting files.")
    print(f"Registered but missing source bundles: {len(missing)}")
    for name in missing:
        print(f"Missing: {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resource-root", required=True, type=Path)
    parser.add_argument("--asset-list", required=True, action="append", type=Path)
    parser.add_argument("--metadata", required=True, type=Path)
    parser.add_argument("--unity-assets-root", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()
    copy_assets(args.resource_root, args.asset_list, args.metadata, args.unity_assets_root, args.destination)


if __name__ == "__main__":
    main()
