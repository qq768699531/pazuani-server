"""Read-only choices for known model and puzzle icon associations."""

import re
from urllib.parse import parse_qs

from database import admin_definitions
from resource_catalog import ROOT_PATH


_PREFIX = ROOT_PATH + "/Android/UI/"
_MODEL = re.compile(r"(img_character/texture_char/No_|img_character_s/texture_char_s/S_No_)"
                    r"([1-9][0-9]{0,9})\.assetbundle")
_PAGE = 20


def choices(db, catalog, query):
    args = parse_qs(query, strict_parsing=True, keep_blank_values=True, max_num_fields=3)
    kind = args.get("kind", [""])[0]
    search = args.get("q", [""])[0]
    page = args.get("page", ["1"])[0]
    if (kind not in ("model", "special") or not args.keys() <= {"kind", "q", "page"}
            or any(len(values) != 1 for values in args.values())
            or not re.fullmatch("[0-9]{0,10}", search) or not re.fullmatch("[1-9][0-9]{0,5}", page)):
        raise ValueError("invalid resource query")
    allowed = admin_definitions.resource_ids(db, kind)
    images = {}
    if kind == "model":
        for key in catalog.files:
            if not key.startswith(_PREFIX):
                continue
            match = _MODEL.fullmatch(key[len(_PREFIX):])
            if match and int(match[2]) < 2 ** 31:
                images.setdefault(int(match[2]), set()).add(
                    "avatar" if match[1].endswith("S_No_") else "portrait")
    ids = sorted(i for i in allowed.union(images) if search in str(i))
    start = (int(page) - 1) * _PAGE
    return {"items": [{"id": i, "selectable": i in allowed,
                       "images": sorted(images.get(i, ()))} for i in ids[start:start + _PAGE]],
            "total": len(ids), "more": start + _PAGE < len(ids)}
