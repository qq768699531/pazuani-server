"""Build content-addressed PNGs using exactly the game preview decoder."""
import argparse
from contextlib import closing
from concurrent.futures import ProcessPoolExecutor
from types import SimpleNamespace
import hashlib
import json
from pathlib import Path
import struct
import tempfile

from database.mysql_store import Pool
from game.resources import preview
from game.resource_catalog import AVATARS, PORTRAITS, ROOT_PATH, load_runtime_catalog

PREFIX = "d1a70a01-a853-4db2-8c73-"
PORTRAIT_PREFIX = "d1a70a02-a853-4db2-8c73-"
FOLDER = "47e31ea0-becd-444c-9f14-48025cd02399"


def file_id(model, kind="avatar"):
    if type(model) is not int or not 0 < model < 2**31:
        raise ValueError("invalid model ID")
    return {"avatar": PREFIX, "portrait": PORTRAIT_PREFIX}[kind] + f"{model:012d}"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def decode(job):
    model, kind, root, metadata, target, key, version = job
    catalog = SimpleNamespace(configured=True, source_root=root, files={key})
    png = preview.character_image(catalog, {"model_id": model}, kind, metadata)
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"not a PNG: {model}")
    width, height = struct.unpack(">II", png[16:24])
    digest = sha(png)
    uid = file_id(model, kind)
    path = target / (uid + "-" + digest + ".png")
    with tempfile.NamedTemporaryFile(dir=target, delete=False) as tmp:
        tmp.write(png)
    Path(tmp.name).replace(path)
    return uid, dict(model=model, width=width, height=height, size=len(png), digest=digest, version=version)


def build(models, catalog, metadata, target, kind="avatar", workers=1):
    target.mkdir(parents=True, exist_ok=True)
    index = target / (kind + "s.json")
    previous = json.loads(index.read_bytes()) if index.is_file() else {}
    common = sha(metadata.read_bytes()) if metadata and metadata.is_file() else ""
    result, jobs = {}, []
    folder = AVATARS + "/S_No_" if kind == "avatar" else PORTRAITS + "/No_"
    for model in sorted(set(models)):
        uid = file_id(model, kind)
        key = f"{ROOT_PATH}/Android/{folder}{model}.assetbundle"
        source = sha(catalog.files[key].read_bytes())
        version = sha(f"png1:{model}:{source}:{common}".encode())
        old = previous.get(uid, {})
        if old.get("version") == version:
            path = target / (uid + "-" + old["digest"] + ".png")
            if path.is_file() and sha(path.read_bytes()) == old["digest"]:
                result[uid] = old
                continue
        jobs.append((model, kind, catalog.source_root, metadata, target, key, version))
    print(kind, "to decode", len(jobs), flush=True)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, (uid, entry) in enumerate(pool.map(decode, jobs), 1):
            result[uid] = entry
            if i % 250 == 0:
                print(kind, "decoded", i, flush=True)
    tmp = index.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, separators=(",", ":")), encoding="utf8")
    tmp.replace(index)
    print("Verified", kind, len(result), flush=True)
    return result


def model_ids(c):
    c.execute("""SELECT model_id FROM character_models
                 UNION SELECT awake_model_id FROM character_models WHERE awake_model_id > 0
                 UNION SELECT costume_model_id FROM character_models WHERE costume_model_id IS NOT NULL""")
    return {model for model, in c}


def render(pool, assets, target, workers=1):
    with pool.lease() as db, db.cursor() as c:
        models = sorted(model_ids(c))
    with tempfile.TemporaryDirectory() as runtime:
        root, catalog = load_runtime_catalog(runtime, assets=assets)
        for kind in ("portrait", "avatar"):
            build(models, catalog, preview.metadata_path(assets, root), target, kind, workers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("runtime", "assets", "target"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool:
        render(pool, args.assets, args.target, args.workers)
