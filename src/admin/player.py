"""Transactional edits of existing player state."""

import math
import re
from datetime import datetime

from database import commander, core, tables
from database.activities import Activities
from database.core import revision
from database.mail import mail_details
from database.restaurant import RestaurantTransaction
from game import numeric_rules, restaurant
from game.domain.recovery import Rules
from game.domain.numeric_rules import validate_display_name, validate_home_settings

from . import progress
from .records import MAIL_FIELDS, mail_record, require_player, validate_user_id


_PREFERENCES = ("awake_picture", "rem_gacha", "rem_gacha_10", "rem_gacha_boss",
                "rem_battle", "rem_friend", "rem_help", "rem_evo")
_HOME = ("display_name", "msn", "neko", "bgno", "fpno", "reduced_flag")


class _PlayerEdit(commander.CommanderTransaction):
    def progression_rules(self):
        return (numeric_rules.load_commander_progression(self._connection),
                numeric_rules.load_recovery_rules(self._connection))

    def replace_resources(self, user_id, stamina, bp, stamina_anchor, bp_anchor, maximum):
        self._connection.change(
            tables.PlayerRecovery,
            dict(stamina=stamina, bp=bp, stamina_anchor=stamina_anchor, bp_anchor=bp_anchor, stamina_max=maximum),
            user_id=user_id)


def _integer(value, label, maximum=2 ** 31 - 1):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(f"invalid {label}")


def _flag(value, label):
    if type(value) is not bool:
        raise ValueError(f"invalid {label}")


_FIELDS = {
    "home": set(_HOME),
    "preferences": set(_PREFERENCES),
    "progress": {"experience", "stamina", "bp"},
    "restaurant": {"manpuku_rate", "realtime_countdown_end"},
}


def _home_section(row):
    if row is None:
        return None
    return {"values": {"display_name": row[0], **row[1]}, "revision": revision(row)}


def _section(db, transaction, user_id, section):
    if section == "home":
        return _home_section(transaction.home_settings(user_id))
    if section == "progress":
        resources = transaction.read(user_id)
        experience = transaction.commander_experience(user_id)
        if experience is None or resources is None:
            return None
        policy = Rules(*resources[4:])
        return {
            "values": {"experience": str(experience), "stamina": resources[0], "bp": resources[2]},
            "limits": {"stamina_max": policy.stamina_storage_limit, "bp_max": policy.bp_storage_limit},
            "revision": revision([str(experience), resources])}
    if section == "restaurant":
        snapshot = RestaurantTransaction(db).edit_snapshot(user_id)
        if snapshot is None:
            return None
        state, _ = snapshot
        values = {"manpuku_rate": state[0], "realtime_countdown_end": bool(state[3])}
        return {"values": values, "revision": revision(snapshot)}
    if section != "preferences":
        raise ValueError("invalid player section")
    row = db.get(tables.PlayerPreferences, user_id=user_id)
    if row is None:
        return None
    flags = tuple(getattr(row, key) for key in _PREFERENCES)
    values = {key: bool(value) for key, value in zip(_PREFERENCES, flags, strict=True)}
    return {"values": values, "revision": revision(flags)}


def player_state(path, user_id):
    validate_user_id(user_id)
    with core.connect(path) as db:
        require_player(db, user_id)
        transaction = commander.CommanderTransaction(db)
        return {key: _section(db, transaction, user_id, key) for key in _FIELDS}


def update_section(path, user_id, section, changes, expected):
    validate_user_id(user_id)
    if (not isinstance(section, str) or section not in _FIELDS or not isinstance(changes, dict) or not changes
            or not set(changes) <= _FIELDS[section] or not isinstance(expected, str)):
        raise ValueError("invalid player section changes")
    with core.connect(path) as db, db:
        db.begin(write=True)
        require_player(db, user_id)
        transaction = _PlayerEdit(db)
        if section == "home":
            previous = transaction.home_settings(user_id)
            current = _home_section(previous)
        else:
            current = _section(db, transaction, user_id, section)
        if current is None:
            raise LookupError("player section is not initialized")
        if current["revision"] != expected:
            raise ValueError("player section changed since it was loaded")
        values = {**current["values"], **changes}
        if section == "home":
            if values["display_name"] is not None:
                validate_display_name(values["display_name"])
            settings = {key: values[key] for key in _HOME if key != "display_name"}
            validate_home_settings(settings)
            transaction.update_home_settings(user_id, values["display_name"],
                                             settings, previous[2], previous[3])
        elif section == "preferences":
            for key in _PREFERENCES:
                _flag(values[key], key)
            db.change(tables.PlayerPreferences, {key: int(values[key]) for key in _PREFERENCES}, user_id=user_id)
        elif section == "restaurant":
            rate = values["manpuku_rate"]
            if type(rate) not in (int, float) or not math.isfinite(rate) or not 0 <= rate <= 1:
                raise ValueError("invalid restaurant fullness")
            _flag(values["realtime_countdown_end"], "restaurant countdown")
            restaurant.edit_saved_state(
                RestaurantTransaction(db), user_id, rate, values["realtime_countdown_end"],
                fullness_changed="manpuku_rate" in changes)
        else:
            progress.edit_progress(transaction, user_id, values, changes)
        return _section(db, transaction, user_id, section)


def update_mail(path, user_id, uid, changes, expected):
    validate_user_id(user_id)
    if (not isinstance(uid, str) or not uid or not isinstance(changes, dict) or not changes
            or not set(changes) <= set(MAIL_FIELDS) or not isinstance(expected, str)):
        raise ValueError("invalid mail changes")
    with core.connect(path) as db, db:
        db.begin(write=True)
        previous = db.execute(mail_details(user_id, uid)).fetchone()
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
        # Both claim queries require an unread message. Only a player claim
        # may mark a pending attachment read, including newly added currency.
        if (values["opened"] and current["claimed"] is False
                and (values["money"] or values["anitama"] or values["item_num"]
                     or Activities(db).value(user_id, "mail.character." + uid))):
            raise ValueError("cannot mark mail with unclaimed attachments as read")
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
            db.change(
                tables.MailRewards, dict(money=values['money'], anitama=values['anitama']), user_id=user_id,
                uid=uid, claimed=0)
        db.change(
            tables.PlayerMail,
            dict(subject=values['subject'], body=values['body'], received_at=date, is_html=int(values['is_html']), opened=int(values['opened'])),
            user_id=user_id, uid=uid)
        return mail_record(db.execute(mail_details(user_id, uid)).fetchone())
