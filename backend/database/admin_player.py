"""Transactional edits of existing player state and local draw configuration."""

import hashlib
import json
import math
import re
from datetime import datetime

import admin_progress
import database
import database.commander
import database.core
import numeric_rules
import server_clock
from .gacha import boss_offer, set_boss_offer, SHARED_PANEL_KINDS, DrawConfig, draw_cost, is_step, read_configs, set_daily_free
from .activities import Activities

from .admin_definitions import _STATEMENTS, _user_id


_PREFERENCES = ("awake_picture", "rem_gacha", "rem_gacha_10", "rem_gacha_boss",
                "rem_battle", "rem_friend", "rem_help", "rem_evo")
_HOME = ("display_name", "msn", "neko", "bgno", "fpno", "reduced_flag")
_MAIL = ("subject", "body", "received_at", "is_html", "opened", "money", "anitama", "claimed")


class _PlayerEdit(database.commander.CommanderTransaction):
    def progression_rules(self):
        return (numeric_rules.load_commander_progression(self._connection),
                numeric_rules.load_recovery_rules(self._connection))

    def replace_resources(self, user_id, stamina, bp, stamina_anchor, bp_anchor, maximum):
        self._connection.execute(_STATEMENTS["update_recovery"], (
            stamina, bp, stamina_anchor, bp_anchor, maximum, user_id))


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
            "values": {"display_name": home[0], **home[1]}, "revision": revision(home)},
        "preferences": None if preferences is None else {
            "values": {key: bool(value) for key, value in zip(_PREFERENCES, preferences)},
            "revision": revision(preferences)},
        "progress": None if experience is None or resources is None else {
            "values": {"experience": str(experience), "stamina": resources[0], "bp": resources[2]},
            "limits": {"stamina_max": resources[4], "bp_max": 2 * resources[6]},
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
    with database.core.connect(path) as db, db:
        db.execute(_STATEMENTS["begin_write"])
        current = _sections(db, user_id)[section]
        if current is None:
            raise LookupError("player section is not initialized")
        if current["revision"] != expected:
            raise ValueError("player section changed since it was loaded")
        values = {**current["values"], **changes}
        transaction = _PlayerEdit(db)
        if section == "home":
            if values["display_name"] is not None:
                numeric_rules.validate_display_name(values["display_name"])
            settings = {key: values[key] for key in _HOME if key != "display_name"}
            numeric_rules.validate_home_settings(settings)
            previous = transaction.home_settings(user_id)
            transaction.update_home_settings(user_id, values["display_name"],
                                             settings, previous[2], previous[3])
        elif section == "preferences":
            for key in _PREFERENCES:
                _flag(values[key], key)
            db.execute(_STATEMENTS["update_preferences"], (*(int(values[key]) for key in _PREFERENCES), user_id))
        elif section == "restaurant":
            rate = values["manpuku_rate"]
            if type(rate) not in (int, float) or not math.isfinite(rate) or not 0 <= rate <= 1:
                raise ValueError("invalid restaurant fullness")
            _flag(values["realtime_countdown_end"], "restaurant countdown")
            db.execute(_STATEMENTS["update_restaurant"], (rate, int(values["realtime_countdown_end"]), user_id))
        else:
            admin_progress.edit_progress(transaction, user_id, values, changes)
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
    with database.core.connect(path) as db, db:
        db.execute(_STATEMENTS["begin_write"])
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


def gacha_kinds(path, eligible, step_eligible):
    """Use the same effective switch as the editor, including scheduled pools."""
    with database.core.connect(path) as db, db:
        db.execute(_STATEMENTS["begin_read"])
        now = server_clock.unix_seconds()
        tx = Activities(db)
        kinds = []
        for kind, config in read_configs(db).items():
            allowed = step_eligible if is_step(kind) else eligible
            enabled = config.enabled_at(now) and not allowed.isdisjoint(tx.draw_weights(kind))
            if kind == "boss" and None in boss_offer(db):
                enabled = False
            kinds.append(dict(kind=kind, title=config.title, enabled=enabled, ends_at=config.ends_at,
                              cost=draw_cost(db, kind).summary()))
        return dict(kinds=kinds, server_time=now)


def _panel_conflicts(db, kind, start, end, now):
    # v63000 仅有一个 box 面板。项目规则允许错峰，切换前须确认重叠的池。
    if kind not in SHARED_PANEL_KINDS:
        return {}
    return {other: config for other, config in read_configs(db).items()
            if other != kind and other in SHARED_PANEL_KINDS and config.enabled_at(now)
            and (end is None or config.starts_at is None or config.starts_at < end)
            and (config.ends_at is None or start is None or start < config.ends_at)}


def _gacha_config(db, kind, eligible=None):
    if not isinstance(kind, str):
        raise ValueError("未知卡池类型")
    row = db.execute(_STATEMENTS["gacha_config"], (kind,)).fetchone()
    if row is None:
        raise ValueError("未知卡池类型")
    config = DrawConfig(*row)
    now = server_clock.unix_seconds()
    weights = Activities(db).draw_weights(kind)
    empty = not weights or (eligible is not None and eligible.isdisjoint(weights))
    values = dict(config._asdict(), enabled=not empty and config.enabled_at(now))
    cost = draw_cost(db, kind)
    if kind == "boss":
        price, stock = boss_offer(db)
        values.update(price=price, stock=stock)
        if price is None or stock is None:
            values["enabled"] = False
    if cost.daily_free is not None:
        values["daily_free"] = cost.daily_free
    conflicts = _panel_conflicts(db, kind, config.starts_at, config.ends_at, now)
    return {"values": values, "empty": empty, "server_time": now,
            "conflicts": {other: row.title for other, row in conflicts.items()},
            "switch_token": revision((kind, conflicts)) if conflicts else None,
            "cost": cost.summary(), "material": cost.material, "item_id": cost.item,
            "revision": revision((kind, *row, empty, cost, values))}


def gacha_config(path, kind="friend", *, eligible=None):
    with database.core.connect(path) as db, db:
        db.execute(_STATEMENTS["begin_read"])
        return _gacha_config(db, kind, eligible)


def update_gacha_config(path, changes, expected, kind="friend", *, eligible=None):
    fields = {"title", "description", "starts_at", "ends_at", "enabled", "daily_free", "switch_token"}
    if kind == "boss":
        fields.update(("price", "stock"))
    if not isinstance(changes, dict) or not changes or not set(changes) <= fields:
        raise ValueError("invalid gacha changes")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            current = _gacha_config(db, kind, eligible)
            if current["revision"] != expected:
                raise ValueError("gacha configuration changed since it was loaded")
            values = {**current["values"], **changes}
            _flag(values["enabled"], "gacha enabled")
            if values["enabled"] and current["empty"]:
                raise ValueError("卡池为空，请先添加可抽取的武将并保存")
            start, end = values["starts_at"], values["ends_at"]
            if any(t is not None and (type(t) is not int or not 0 <= t < 2**31) for t in (start, end)):
                raise ValueError("开放时间超出客户端范围")
            if start is not None and end is not None and start >= end:
                raise ValueError("结束时间必须晚于开放时间")
            if any(not isinstance(values[key], str) or not values[key].strip() or len(values[key]) > maximum
                   for key, maximum in (("title", 100), ("description", 1000))):
                raise ValueError("请检查卡池标题和说明")
            conflicts = _panel_conflicts(db, kind, start, end, current["server_time"]) if values["enabled"] else {}
            if "switch_token" in changes:
                if (set(changes) != {"enabled", "switch_token"} or not conflicts
                        or changes["switch_token"] != current["switch_token"]):
                    raise ValueError("共用入口的卡池已变化，请重新确认")
                db.executemany(_STATEMENTS["close_shared_pool"], [(other,) for other in conflicts])
            elif conflicts:
                raise ValueError("共用入口的开放时间与「" + next(iter(conflicts.values())).title + "」重叠")
            if kind == "boss":
                for field in ("price", "stock"):
                    if field in changes:
                        _integer(changes[field], field)
                if values["enabled"] and None in (values["price"], values["stock"]):
                    raise ValueError("请先填写首领召唤价格和 stock")
                if {"price", "stock"} & changes.keys():
                    set_boss_offer(db, values["price"], values["stock"])
            if "daily_free" in changes:
                set_daily_free(db, kind, changes["daily_free"])
            db.execute(_STATEMENTS["update_gacha_config"], (
                values["title"], values["description"], start, end, int(values["enabled"]), kind))
            result = _gacha_config(db, kind, eligible)
            result["closed"] = list(conflicts)
            return result
