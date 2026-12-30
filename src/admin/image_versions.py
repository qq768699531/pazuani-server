"""Version preview URLs independently using the deployed resource snapshot."""

import hashlib
import json

from game.resources import preview
from . import resources


def digest(data):
    return hashlib.sha256(data).hexdigest()[:24]


def build(catalog, root):
    result = {"avatar": {}, "portrait": {}, "attribute": {}, "special": {}}
    for url, path in catalog.files.items() if catalog.configured else ():
        if not url.startswith(resources._PREFIX):
            continue
        match = resources._MODEL.fullmatch(url[len(resources._PREFIX):])
        if not match:
            continue
        kind = "avatar" if match[1].endswith("S_No_") else "portrait"
        source = catalog.preload_digests.get(url)
        if source is None:
            with path.open("rb") as stream:
                source = hashlib.file_digest(stream, "sha256").hexdigest()
        # Bump the renderer revision when the bundle-to-PNG transformation changes.
        result[kind][int(match[2])] = digest(f"png1:{match[2]}:{source}".encode())
    if root is not None:
        try:
            for index in range(5):
                result["attribute"][index] = digest(preview.attribute_icon(root, index))
            for index in range(20):
                for attribute in range(-1, 5):
                    result["special"][f"{index}:{attribute}"] = digest(
                        preview.special_icon(root, index, attribute))
        except preview.PreviewError:
            # Unavailable previews retain the normal diagnostic response.
            pass
    return result


def manifest(server):
    with server.preview_lock:
        if not hasattr(server, "image_versions"):
            server.image_versions = build(server.preview_catalog, server.preview_atlas_root)
        catalog = server.character_catalog
        if getattr(server, "image_catalog", None) is not catalog:
            models = {key: row["model_id"] for key, row in catalog.items()}
            data = json.dumps(dict(server.image_versions, characters=models),
                              sort_keys=True, separators=(",", ":")).encode()
            server.image_manifest = (digest(data), data)
            server.image_catalog = catalog
        return server.image_manifest
