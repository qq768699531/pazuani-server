"""Transactional edits of existing player state and local draw configuration."""

import hashlib
import json
import math
import re
from datetime import datetime

import commander_state
import database
import database.commander
import database.core
import numeric_rules
import recovery
import server_clock

from .admin_definitions import _STATEMENTS, _user_id


_PREFERENCES = ("awake_picture", "rem_gacha", "rem_gacha_10", "rem_gacha_boss",
                "rem_battle", "rem_friend", "rem_help", "rem_evo")
_HOME = ("display_name", "msn", "neko", "bgno", "fpno", "reduced_flag")
_MAIL = ("subject", "body", "received_at", "is_html", "opened", "money", "anitama", "claimed")


def revision(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode("utf-8")).hexdigest()


def _integer(value, label, maximum=2 ** 31 - 1):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(f"invalid {label}")


def _flag(value, label):
    if type(value) is not bool:
        raise ValueError(f"invalid {label}")


def _sections(db, user_id):
    if db.execute(_STATEMENTS["player"], (user_id,)).fetchone() is None:
        raise LookupError("player not found")
    transaction = database.commander.CommanderTransaction(db)
    home = transaction.home_settings(user_id)
    resources = transaction.read(user_id)
    experience = transaction.commander_experience(user_id)
    preferences = db.execute(_STATEMENTS["player_preferences"], (user_id,)).fetchone()
    restaurant = db.execute(_STATEMENTS["player_restaurant"], (user_id,)).fetchone()
    sections = {
        "home": None if home is None else {
            "values": {"display_name": home[0], **json.loads(home[1])}, "revision": revision(home)},
        "preferences": {
            "values": {key: bool(value) for key, value in zip(_PREFERENCES, preferences or (0,) * 8)},
            "revision": revision(preferences)},
        "progress": None if experience is None or resources is None else {
            "values": {"experience": str(experience), "stamina": resources[0], "bp": resources[2]},
            "limits": {"stamina_max": resources[4], "bp_max": resources[6]},
            "revision": revision([str(experience), resources])},
        "restaurant": None if restaurant is None else {
            "values": {"manpuku_rate": restaurant[0], "realtime_countdown_end": bool(restaurant[3])},
            "revision": revision(restaurant)},
    }
    return sections


def player_state(path, user_id):
    _user_id(user_id)
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_read"])
        return _sections(db, user_id)


def update_section(path, user_id, section, changes, expected):
    _user_id(user_id)
    fields = {"home": set(_HOME), "preferences": set(_PREFERENCES),
              "progress": {"experience", "stamina", "bp"},
              "restaurant": {"manpuku_rate", "realtime_countdown_end"}}
    if (not isinstance(section, str) or section not in fields or not isinstance(changes, dict) or not changes
            or not set(changes) <= fields[section] or not isinstance(expected, str)):
        raise ValueError("invalid player section changes")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            current = _sections(db, user_id)[section]
            if current is None:
                raise LookupError("player section is not initialized")
            if current["revision"] != expected:
                raise ValueError("player section changed since it was loaded")
            values = {**current["values"], **changes}
            transaction = database.commander.CommanderTransaction(db)
            if section == "home":
                if values["display_name"] is not None:
                    numeric_rules.validate_display_name(values["display_name"])
                settings = {key: values[key] for key in _HOME if key != "display_name"}
                numeric_rules.validate_home_settings(settings)
                previous = transaction.home_settings(user_id)
                transaction.update_home_settings(user_id, values["display_name"],
                                                 json.dumps(settings), previous[2], previous[3])
            elif section == "preferences":
                for key in _PREFERENCES:
                    _flag(values[key], key)
                db.execute(_STATEMENTS["update_preferences"], (user_id, *(int(values[key]) for key in _PREFERENCES)))
            elif section == "restaurant":
                rate = values["manpuku_rate"]
                if type(rate) not in (int, float) or not math.isfinite(rate) or not 0 <= rate <= 1:
                    raise ValueError("invalid restaurant fullness")
                _flag(values["realtime_countdown_end"], "restaurant countdown")
                db.execute(_STATEMENTS["update_restaurant"], (rate, int(values["realtime_countdown_end"]), user_id))
            else:
                text = values["experience"]
                if not isinstance(text, str) or not re.fullmatch(r"0|[1-9][0-9]{0,4095}", text):
                    raise ValueError("invalid commander experience")
                experience = int(text)
                commander_rules = numeric_rules.load_commander_progression(db)
                resource_rules = numeric_rules.load_recovery_rules(db)
                old_position = commander_state.position(transaction, user_id, commander_rules)
                old_rules = commander_state.recovery_rules(old_position.level, resource_rules)
                transaction.save_commander_experience(user_id, experience)
                position = commander_state.position(transaction, user_id, commander_rules)
                rules = commander_state.recovery_rules(position.level, resource_rules)
                now = server_clock.unix_seconds()
                if old_rules.stamina_max != rules.stamina_max:
                    try:
                        settled = recovery.update_in_transaction(transaction, user_id, old_rules, now=now)
                    except recovery.RecoveryConflict as error:
                        raise ValueError(str(error)) from error
                    for key in ("stamina", "bp"):
                        if key not in changes:
                            values[key] = settled[key]
                _integer(values["stamina"], "stamina", rules.stamina_max)
                _integer(values["bp"], "BP", rules.bp_max)
                previous = transaction.read(user_id)
                stamina_anchor = now if "stamina" in changes else previous[1]
                bp_anchor = now if "bp" in changes else previous[3]
                db.execute(_STATEMENTS["update_recovery"], (
                    values["stamina"], values["bp"], stamina_anchor, bp_anchor, rules.stamina_max, user_id))
            return _sections(db, user_id)[section]


def mail_record(row):
    values = dict(zip(_MAIL, row))
    for key in ("is_html", "opened"):
        values[key] = bool(values[key])
    values["claimed"] = None if row[7] is None else bool(row[7])
    return {**values, "revision": revision(row)}


def update_mail(path, user_id, uid, changes, expected):
    _user_id(user_id)
    if (not isinstance(uid, str) or not uid or not isinstance(changes, dict) or not changes
            or not set(changes) <= set(_MAIL) - {"claimed"} or not isinstance(expected, str)):
        raise ValueError("invalid mail changes")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            previous = db.execute(_STATEMENTS["edit_mail"], (user_id, uid)).fetchone()
            if previous is None:
                raise LookupError("mail not found")
            current = mail_record(previous)
            if current["revision"] != expected:
                raise ValueError("mail changed since it was loaded")
            values = {**current, **changes}
            if (not isinstance(values["subject"], str) or not values["subject"].strip()
                    or len(values["subject"]) > 100 or not isinstance(values["body"], str)
                    or len(values["body"]) > 4000):
                raise ValueError("invalid mail text")
            for key in ("is_html", "opened"):
                _flag(values[key], key)
            date = values["received_at"]
            if not isinstance(date, str) or not re.fullmatch(
                    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", date):
                raise ValueError("invalid mail date")
            datetime.fromisoformat(date[:-1] + "+00:00")
            if set(changes) & {"money", "anitama"}:
                if current["claimed"] is not False:
                    raise ValueError("only unclaimed mail attachments can be edited")
                for key in ("money", "anitama"):
                    _integer(values[key], f"mail {key}")
                db.execute(_STATEMENTS["update_mail_reward"], (values["money"], values["anitama"], user_id, uid))
            db.execute(_STATEMENTS["update_mail_content"], (
                values["subject"], values["body"], date, int(values["is_html"]), int(values["opened"]), user_id, uid))
            return mail_record(db.execute(_STATEMENTS["edit_mail"], (user_id, uid)).fetchone())


def _gacha_config(db):
    row = db.execute(_STATEMENTS["gacha_config"]).fetchone()
    if row is None:
        raise LookupError("local gacha configuration unavailable")
    return {"values": {"enabled": bool(row[0]), "title": row[1],
                       "description": row[2], "max_inventory": row[3]}, "revision": revision(row)}


def gacha_config(path):
    with database.core.connect(path) as db:
        return _gacha_config(db)


def update_gacha_config(path, changes, expected):
    if (not isinstance(changes, dict) or not changes
            or not set(changes) <= {"enabled", "title", "description", "max_inventory"}):
        raise ValueError("invalid local gacha changes")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            current = _gacha_config(db)
            if current["revision"] != expected:
                raise ValueError("local gacha configuration changed since it was loaded")
            values = {**current["values"], **changes}
            _flag(values["enabled"], "gacha enabled")
            _integer(values["max_inventory"], "gacha inventory capacity")
            if (values["max_inventory"] == 0 or any(not isinstance(values[key], str)
                    or not values[key].strip() or len(values[key]) > maximum
                    for key, maximum in (("title", 100), ("description", 1000)))):
                raise ValueError("invalid local gacha configuration")
            db.execute(_STATEMENTS["update_gacha_config"], (
                int(values["enabled"]), values["title"], values["description"], values["max_inventory"]))
            return _gacha_config(db)
