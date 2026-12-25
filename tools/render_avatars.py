"""Build content-addressed PNGs using exactly the game preview decoder."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import struct
import tempfile

from database.mysql_store import Pool
from game.admin import preview
from game.resource_catalog import AVATARS, ROOT_PATH, load_runtime_catalog

PREFIX = "d1a70a01-a853-4db2-8c73-"
FOLDER = "47e31ea0-becd-444c-9f14-48025cd02399"


def file_id(model):
    if type(model) is not int or not 0 < model < 2**31:
        raise ValueError("invalid model ID")
    return PREFIX + f"{model:012d}"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build(models, catalog, metadata, target):
    target.mkdir(parents=True, exist_ok=True)
    index = target / "avatars.json"
    previous = json.loads(index.read_bytes()) if index.is_file() else {}
    common = sha(metadata.read_bytes()) if metadata and metadata.is_file() else ""
    result = {}
    for i, model in enumerate(sorted(set(models)), 1):
        uid = file_id(model)
        key = f"{ROOT_PATH}/Android/{AVATARS}/S_No_{model}.assetbundle"
        source = sha(catalog.files[key].read_bytes())
        version = sha(f"png1:{model}:{source}:{common}".encode())
        old = previous.get(uid, {})
        if old.get("version") == version:
            path = target / (uid + "-" + old["digest"] + ".png")
            if path.is_file() and sha(path.read_bytes()) == old["digest"]:
                result[uid] = old
                continue
        png = preview.character_image(catalog, {"model_id": model}, "avatar", metadata)
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(f"not a PNG: {model}")
        width, height = struct.unpack(">II", png[16:24])
        digest = sha(png)
        name = uid + "-" + digest + ".png"
        path = target / name
        if not path.exists() or sha(path.read_bytes()) != digest:
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(png)
            tmp.replace(path)
        result[uid] = dict(model=model, width=width, height=height, size=len(png), digest=digest, version=version)
        if i % 500 == 0:
            print("Decoded through", i, flush=True)
    tmp = index.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, separators=(",", ":")), encoding="utf8")
    tmp.replace(index)
    print("Verified PNGs", len(result), flush=True)
    return result


def render(pool, assets, target):
    with pool.lease() as db, db.cursor() as c:
        c.execute("SELECT DISTINCT model_id FROM characters")
        models = [row[0] for row in c]
    with tempfile.TemporaryDirectory() as runtime:
        root, catalog = load_runtime_catalog(runtime, assets=assets)
        return build(models, catalog, preview.metadata_path(assets, root), target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("runtime", "assets", "target"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool:
        render(pool, args.assets, args.target)
