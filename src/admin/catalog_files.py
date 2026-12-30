"""Read only published Directus images. Thumbnail bytes live in a bounded RAM cache."""

import re
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from threading import Lock
from time import monotonic

from sqlalchemy import and_, column, select, table

from database.tables import CharacterModels


# avatar 和 portrait 是 Directus 管理的不可见虚拟列，不参与游戏表同步。
_FILES = table("directus_files", column("id"), column("storage"), column("type"), column("filename_disk"))


def _image_links(keys):
    avatar, portrait = _FILES.alias("avatar_file"), _FILES.alias("portrait_file")
    return (select(CharacterModels.id, CharacterModels.model_id, avatar.c.filename_disk, portrait.c.filename_disk)
            .select_from(CharacterModels)
            .join(avatar, and_(avatar.c.id == column("avatar"), avatar.c.storage == "local",
                               avatar.c.type == "image/png"))
            .join(portrait, and_(portrait.c.id == column("portrait"), portrait.c.storage == "local",
                                 portrait.c.type == "image/png"))
            .where(CharacterModels.id.in_(keys)))


def png_version(name):
    return name[-68:-44]


def thumb_version(name):
    # Change the revision when the WebP encoding settings change.
    return sha256(("webp1:" + name).encode()).hexdigest()[:24]


def _original(path):
    if path.is_symlink():
        raise LookupError("invalid catalog image")
    try:
        data = path.read_bytes()
    except OSError as error:
        raise LookupError("catalog image unavailable") from error
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or sha256(data).hexdigest() != path.stem[-64:]:
        raise LookupError("catalog image mismatch")
    return data


@lru_cache(maxsize=2048)
def _thumbnail(path):
    from PIL import Image

    with Image.open(BytesIO(_original(path)), formats=["PNG"]) as image:
        if image.size != (128, 128):
            raise LookupError("unexpected avatar dimensions")
        output = BytesIO()
        image.save(output, "WEBP", quality=82, method=3)
        return output.getvalue()


class CatalogFiles:
    def __init__(self, pool, uploads):
        self.pool = pool
        self.uploads = Path(uploads)
        self._links = {}
        self._lock = Lock()

    def references(self, models):
        """Batch the visible page, never query MySQL once per thumbnail."""
        now = monotonic()
        with self._lock:
            result = {key: link[2] for key, model in models.items()
                      if (link := self._links.get(key)) and link[0] == model and link[1] > now}
        missing = list(models.keys() - result.keys())
        if missing:
            with self.pool.connection() as db:
                rows = db.execute(_image_links(missing)).fetchall()
            updates = {}
            for key, model, avatar, portrait in rows:
                if model != models[key]:
                    raise LookupError("catalog model changed")
                for prefix, name in (("d1a70a01", avatar), ("d1a70a02", portrait)):
                    if not name or not re.fullmatch(
                            rf"{prefix}-a853-4db2-8c73-{model:012d}-[0-9a-f]{{64}}\.png", name):
                        raise LookupError("invalid Directus image")
                result[key] = {"avatar": avatar, "portrait": portrait}
                updates[key] = (model, monotonic() + 60, result[key])
            if len(updates) != len(missing):
                raise LookupError("missing Directus image")
            with self._lock:
                self._links.update(updates)
        return result

    def picture(self, key, model, part, query):
        thumb = part == "avatar" and query.startswith("thumb=")
        if query and not re.fullmatch(("thumb" if thumb else "v") + "=[0-9a-f]{24}", query):
            raise ValueError("invalid image version")
        name = self.references({key: model})[key][part]
        if thumb:
            return _thumbnail(self.uploads / name), "image/webp", query == "thumb=" + thumb_version(name)
        return _original(self.uploads / name), "image/png", query == "v=" + png_version(name)
