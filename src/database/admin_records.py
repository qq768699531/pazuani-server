"""Canonical admin record versions shared by detail and edit queries."""

import hashlib
import json


MAIL_FIELDS = ("subject", "body", "received_at", "is_html", "opened", "money", "anitama")


def revision(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode("utf-8")).hexdigest()


def mail_record(row):
    values = dict(zip((*MAIL_FIELDS, "claimed", "item_id", "item_num"), row, strict=True))
    for key in ("is_html", "opened"):
        values[key] = bool(values[key])
    values["claimed"] = None if values["claimed"] is None else bool(values["claimed"])
    return {**values, "revision": revision(row)}
