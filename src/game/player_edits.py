"""Transactional edits of existing player state."""

import math
import re
from datetime import datetime

from database import catalog_queries as queries, core, tables
from database.activities import Activities
from database.core import revision
from database.mail import mail_details
from database.restaurant import RestaurantTransaction
from game import account_deletion, commander_state, friends, home_state, numeric_rules, preferences, restaurant, wallet
from game.domain.recovery import Rules
from game.player import require_player, validate_user_id

PAGE_SIZE = 50
MAIL_FIELDS = ("subject", "body", "received_at", "is_html", "opened", "money", "anitama")


def mail_record(row):
    values = dict(zip((*MAIL_FIELDS, "claimed", "item_id", "item_num"), row, strict=True))
    for key in ("is_html", "opened"):
        values[key] = bool(values[key])
    values["claimed"] = None if values["claimed"] is None else bool(values["claimed"])
    return {**values, "revision": revision(row)}


_HOME = ("display_name", "msn", "neko", "bgno", "fpno", "reduced_flag")


def _integer(value, label, maximum=2 ** 31 - 1):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(f"invalid {label}")


def _flag(value, label):
    if type(value) is not bool:
        raise ValueError(f"invalid {label}")


_FIELDS = {
    "home": set(_HOME),
    "preferences": set(preferences.FIELDS),
    "progress": {"experience", "stamina", "bp"},
    "restaurant": {"manpuku_rate", "realtime_countdown_end"},
}


def _home_section(row):
    if row is None:
        return None
    return {"values": {"display_name": row[0], **row[1]}, "revision": revision(row)}


def _section(transaction, user_id, section):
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
        snapshot = transaction.edit_snapshot(user_id)
        if snapshot is None:
            return None
        state, _ = snapshot
        values = {"manpuku_rate": state[0], "realtime_countdown_end": bool(state[3])}
        return {"values": values, "revision": revision(snapshot)}
    if section != "preferences":
        raise ValueError("invalid player section")
    row = transaction.connection.get(tables.PlayerPreferences, user_id=user_id)
    if row is None:
        return None
    flags = tuple(getattr(row, key) for key in preferences.FIELDS)
    values = {key: bool(value) for key, value in zip(preferences.FIELDS, flags, strict=True)}
    return {"values": values, "revision": revision(flags)}


def player_state(path, user_id):
    validate_user_id(user_id)
    with core.transaction(path, RestaurantTransaction, write=False) as transaction:
        require_player(transaction.connection, user_id)
        return {key: _section(transaction, user_id, key) for key in _FIELDS}


def friend_detail(path, user_id):
    user = validate_user_id(user_id)
    rules = numeric_rules.load_commander_progression(path)
    with core.transaction(path, Activities) as tx:
        if not tx.save_exists(user):
            raise LookupError("player not found")
        linked = tx.friends(user)
        data = {"user_id": user, "capacity": friends.limits(tx, user, rules)[2],
                "friends": [{"user_id": other, "since": since} for other, since in linked.items()],
                "incoming": tx.incoming(user), "outgoing": tx.outgoing(user)}
        return {**data, "revision": revision(data)}


def update_section(path, user_id, section, changes, expected):
    validate_user_id(user_id)
    if (not isinstance(section, str) or section not in _FIELDS or not isinstance(changes, dict) or not changes
            or not set(changes) <= _FIELDS[section] or not isinstance(expected, str)):
        raise ValueError("invalid player section changes")
    with core.transaction(path, RestaurantTransaction) as transaction:
        db = transaction.connection
        require_player(db, user_id)
        current = _section(transaction, user_id, section)
        if current is None:
            raise LookupError("player section is not initialized")
        if current["revision"] != expected:
            raise ValueError("player section changed since it was loaded")
        values = {**current["values"], **changes}
        if section == "home":
            settings = {key: values[key] for key in _HOME if key != "display_name"}
            name, settings = home_state.menu_settings((values["display_name"], settings))
            transaction.update_home_settings(user_id, name, settings)
        elif section == "preferences":
            for key in preferences.FIELDS:
                _flag(values[key], key)
            preferences.save(db, user_id, {key: int(values[key]) for key in preferences.FIELDS})
        elif section == "restaurant":
            rate = values["manpuku_rate"]
            if type(rate) not in (int, float) or not math.isfinite(rate) or not 0 <= rate <= 1:
                raise ValueError("invalid restaurant fullness")
            _flag(values["realtime_countdown_end"], "restaurant countdown")
            restaurant.edit_saved_state(
                transaction, user_id, rate, values["realtime_countdown_end"],
                fullness_changed="manpuku_rate" in changes)
        else:
            commander_state.edit_progress(transaction, user_id, values, changes)
        return _section(transaction, user_id, section)


def update_mail(path, user_id, uid, changes, expected):
    validate_user_id(user_id)
    if (not isinstance(uid, str) or not uid or not isinstance(changes, dict) or not changes
            or not set(changes) <= set(MAIL_FIELDS) or not isinstance(expected, str)):
        raise ValueError("invalid mail changes")
    with core.transaction(path) as db:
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


def list_players(path, search, page, page_size=PAGE_SIZE, *,
                 sort="user_id", desc=False, character_id=None, character_id_min=None, character_id_max=None):
    if (not isinstance(search, str) or len(search) > 100
            or type(page) is not int or not 1 <= page <= 2 ** 31):
        raise ValueError("invalid search or page")
    with core.connect(path) as db:
        query = queries.players(search, character_id, character_id_min, character_id_max)
        total, rows = queries.list_page(db, query, tables.PlayerSaves, {"user_id", "character_id"}, sort, desc, page, page_size)
        return {"total": total, "page": page, "page_size": page_size,
                "players": [row.record() for row in rows]}


def player_detail(path, user_id):
    validate_user_id(user_id)
    with core.connect(path) as db:
        player = db.get(tables.PlayerSaves, user_id=user_id)
        if player is None:
            raise LookupError("player not found")
        balance = Activities(db).wallet_balance(user_id)
        items = db.execute(queries.player_items(user_id)).fetchall()
        mails = db.execute(mail_details(user_id)).fetchall()
        return {
            **player.record(),
            "deletion_deadline": account_deletion.deadline(db, user_id),
            "wallet": None if balance is None else {"money": balance[0], "anitama": balance[1]},
            "items": [{"id": row[0], "name": row[1], "quantity": row[2]} for row in items],
            "mail": [{"uid": row[0], **mail_record(row[1:])} for row in mails],
        }


def _update_items(db, user_id, changes):
    items = changes["items"]
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        raise ValueError("invalid item changes")
    edits = {}
    for item in items:
        if (not isinstance(item, dict) or set(item) != {"id", "quantity", "expected"}
                or type(item["id"]) is not int or not -(2 ** 31) <= item["id"] < 2 ** 31
                or type(item["quantity"]) is not int or not 0 <= item["quantity"] < 2 ** 31
                or type(item["expected"]) is not int or not 0 <= item["expected"] < 2 ** 31
                or item["id"] in edits):
            raise ValueError("invalid item change")
        edits[item["id"]] = item
    quantities = queries.item_quantities(db, user_id, sorted(edits))
    for key, item in edits.items():
        if key not in quantities:
            raise LookupError("player item not found")
        if quantities[key] != item["expected"]:
            raise ValueError("player item changed since it was loaded")
    db.change_many(tables.PlayerItems, (tables.PlayerItems.num,),
                   [(edits[key]["quantity"], user_id, key) for key in sorted(edits)])


def update_player(path, user_id, changes):
    validate_user_id(user_id)
    if not isinstance(changes, dict) or not changes or not set(changes) <= {"wallet", "items"}:
        raise ValueError("invalid player changes")
    with core.transaction(path, Activities) as tx:
        db = tx.connection
        require_player(db, user_id)
        if "wallet" in changes:
            wallet.replace(tx, user_id, changes["wallet"])
        if "items" in changes:
            _update_items(db, user_id, changes)
