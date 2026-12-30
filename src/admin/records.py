"""Queries and record checks shared by management forms."""

from pathlib import Path

from database import tables

from database.core import load_statements, revision


SQL = load_statements(Path(__file__).with_name("statements.sql"))
MAIL_FIELDS = ("subject", "body", "received_at", "is_html", "opened", "money", "anitama")


def validate_user_id(user_id):
    if (not isinstance(user_id, str) or not user_id or len(user_id.encode("utf-8")) > 256
            or any(ord(char) < 32 or ord(char) == 127 for char in user_id)):
        raise ValueError("invalid player id")
    return user_id


def require_player(db, user_id):
    if db.fetch(tables.PlayerSaves, user_id=user_id).fetchone() is None:
        raise LookupError("player not found")


def mail_record(row):
    values = dict(zip((*MAIL_FIELDS, "claimed", "item_id", "item_num"), row, strict=True))
    for key in ("is_html", "opened"):
        values[key] = bool(values[key])
    values["claimed"] = None if values["claimed"] is None else bool(values["claimed"])
    return {**values, "revision": revision(row)}
