"""Read-only choices for known model and puzzle icon associations."""

import re
import threading
from urllib.parse import parse_qs
from weakref import WeakKeyDictionary

from game.character_collection import AWAKENING_ONLY_MODELS, SPECIAL_ART_START
from database import catalog_queries
from resources.resource_catalog import ROOT_PATH, ResourceCatalog


_PREFIX = ROOT_PATH + "/Android/UI/"
_MODEL = re.compile(r"(img_character/texture_char/No_|img_character_s/texture_char_s/S_No_)"
                    r"([1-9][0-9]{0,9})\.assetbundle")
_PAGE = 20
_MODEL_IMAGES = WeakKeyDictionary()
_MODEL_IMAGES_LOCK = threading.Lock()


def _model_images(catalog):
    images = _MODEL_IMAGES.get(catalog) if isinstance(catalog, ResourceCatalog) else None
    if images is not None:
        return images
    images = {}
    for key in catalog.files:
        if not key.startswith(_PREFIX):
            continue
        match = _MODEL.fullmatch(key[len(_PREFIX):])
        if match and int(match[2]) < 2 ** 31:
            images.setdefault(int(match[2]), set()).add(
                "avatar" if match[1].endswith("S_No_") else "portrait")
    if isinstance(catalog, ResourceCatalog):
        with _MODEL_IMAGES_LOCK:
            return _MODEL_IMAGES.setdefault(catalog, images)
    return images


def is_base_model(model):
    return model < SPECIAL_ART_START and model not in AWAKENING_ONLY_MODELS


def choices(db, catalog, query):
    args = parse_qs(query, strict_parsing=True, keep_blank_values=True, max_num_fields=3)
    kind = args.get("kind", [""])[0]
    search = args.get("q", [""])[0]
    page = args.get("page", ["1"])[0]
    if (kind not in ("model", "special", "portrait") or not args.keys() <= {"kind", "q", "page"}
            or any(len(values) != 1 for values in args.values())
            or not re.fullmatch("[0-9]{0,10}", search) or not re.fullmatch("[1-9][0-9]{0,5}", page)):
        raise ValueError("invalid resource query")
    images = _model_images(catalog) if kind in ("model", "portrait") else {}
    if kind == "portrait":
        # Event actors may also use scene art and costume portraits without avatars.
        images = {key: ["portrait"] for key, parts in images.items() if "portrait" in parts}
        allowed = set(images)
    else:
        allowed = catalog_queries.resource_ids(db, kind)
    ids = sorted(i for i in allowed.union(images) if search in str(i))
    complete = getattr(catalog, "complete_models", None)
    if kind == "model":
        allowed = {model for model in allowed if is_base_model(model)}
    if kind == "model" and complete is not None:
        allowed = allowed.intersection(complete)
    start = (int(page) - 1) * _PAGE
    return {"items": [{"id": i, "selectable": i in allowed,
                       "images": sorted(images.get(i, ()))} for i in ids[start:start + _PAGE]],
            "total": len(ids), "more": start + _PAGE < len(ids)}
