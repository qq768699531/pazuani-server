"""Transactional edits of existing player state and local draw configuration."""

import math
import re
from datetime import datetime

from game import admin_progress
from game.domain.recovery import Rules
import database
import database.commander
import database.core
from game import numeric_rules
from game import server_clock
from game import restaurant
from .restaurant import RestaurantTransaction
from .gacha import boss_configuration, boss_cost, boss_offer, set_boss_offer, SHARED_PANEL_KINDS, DrawConfig, draw_cost, is_step, read_configs, set_daily_free
from .activities import Activities
from . import gacha as pool_store

from .admin_records import MAIL_FIELDS, mail_record, revision
from .admin_definitions import _STATEMENTS, _user_id


_PREFERENCES = ("awake_picture", "rem_gacha", "rem_gacha_10", "rem_gacha_boss",
                "rem_battle", "rem_friend", "rem_help", "rem_evo")
_HOME = ("display_name", "msn", "neko", "bgno", "fpno", "reduced_flag")


class _PlayerEdit(database.commander.CommanderTransaction):
    def progression_rules(self):
        return (numeric_rules.load_commander_progression(self._connection),
                numeric_rules.load_recovery_rules(self._connection))

    def replace_resources(self, user_id, stamina, bp, stamina_anchor, bp_anchor, maximum):
        self._connection.execute(_STATEMENTS["update_recovery"], (
            stamina, bp, stamina_anchor, bp_anchor, maximum, user_id))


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


def _require_player(db, user_id):
    if db.execute(_STATEMENTS["player"], (user_id,)).fetchone() is None:
        raise LookupError("player not found")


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
    row = db.execute(_STATEMENTS["player_" + section], (user_id,)).fetchone()
    if row is None:
        return None
    if section == "preferences":
        values = {key: bool(value) for key, value in zip(_PREFERENCES, row, strict=True)}
    else:
        raise ValueError("invalid player section")
    return {"values": values, "revision": revision(row)}


def player_state(path, user_id):
    _user_id(user_id)
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_read"])
        _require_player(db, user_id)
        transaction = database.commander.CommanderTransaction(db)
        return {key: _section(db, transaction, user_id, key) for key in _FIELDS}


def update_section(path, user_id, section, changes, expected):
    _user_id(user_id)
    if (not isinstance(section, str) or section not in _FIELDS or not isinstance(changes, dict) or not changes
            or not set(changes) <= _FIELDS[section] or not isinstance(expected, str)):
        raise ValueError("invalid player section changes")
    with database.core.connect(path) as db, db:
        db.execute(_STATEMENTS["begin_write"])
        _require_player(db, user_id)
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
                numeric_rules.validate_display_name(values["display_name"])
            settings = {key: values[key] for key in _HOME if key != "display_name"}
            numeric_rules.validate_home_settings(settings)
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
            restaurant.edit_saved_state(
                RestaurantTransaction(db), user_id, rate, values["realtime_countdown_end"],
                fullness_changed="manpuku_rate" in changes)
        else:
            admin_progress.edit_progress(transaction, user_id, values, changes)
        return _section(db, transaction, user_id, section)


def update_mail(path, user_id, uid, changes, expected):
    _user_id(user_id)
    if (not isinstance(uid, str) or not uid or not isinstance(changes, dict) or not changes
            or not set(changes) <= set(MAIL_FIELDS) or not isinstance(expected, str)):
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
    if kind == "boss":
        config, weights, (price, stock) = boss_configuration(db)
        cost = boss_cost(price, stock)
    else:
        row = db.execute(_STATEMENTS["gacha_config"], (kind,)).fetchone()
        if row is None:
            raise ValueError("未知卡池类型")
        config = DrawConfig(*row)
        weights = Activities(db).draw_weights(kind)
        cost = draw_cost(db, kind)
    now = server_clock.unix_seconds()
    empty = not weights or (eligible is not None and eligible.isdisjoint(weights))
    values = dict(config._asdict(), enabled=not empty and config.enabled_at(now))
    if kind == "boss":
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
            "revision": revision((kind, *config, empty, cost, values))}


def gacha_config(path, kind="friend", *, eligible=None):
    with database.core.connect(path) as db, db:
        db.execute(_STATEMENTS["begin_read"])
        return _gacha_config(db, kind, eligible)


def update_gacha_config(path, changes, expected, kind="friend", *, eligible=None):
    with database.core._write_transaction(path) as db:
        return _update_config(db, changes, expected, kind, eligible)


def _update_config(db, changes, expected, kind, eligible):
    fields = {"title", "description", "starts_at", "ends_at", "enabled", "daily_free", "switch_token"}
    if kind == "boss":
        fields.update(("price", "stock"))
    if not isinstance(changes, dict) or not changes or not set(changes) <= fields:
        raise ValueError("invalid gacha changes")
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


def _pool_form(db, kind, eligible):
    config = _gacha_config(db, kind, eligible)
    roster = pool_store.read_roster(db, kind)
    sequence = db.execute("SELECT sequence_no FROM draw_pool_config WHERE kind=?", (kind,)).fetchone()[0]
    token = revision((sequence, config["revision"], config["switch_token"], roster["revision"]))
    return dict(config["values"], kind=kind, sequence_no=sequence, form_revision=token,
                entries=roster["entries"], cost=config["cost"], empty=bool(config["empty"]),
                conflicts=config["conflicts"])


def pool_form(path, kind, eligible):
    with database.core.connect(path) as db, db:
        db.execute(_STATEMENTS["begin_read"])
        return _pool_form(db, kind, eligible)


def edit_pool(path, kind, expected, changes, eligible, *, delete=False):
    """Lock and version the config and shared roster together before any writes."""
    with database.core._write_transaction(path) as db:
        current = _pool_form(db, kind, eligible)
        if current["form_revision"] != expected:
            raise ValueError("pool changed since it was loaded")
        if delete:
            return pool_store.delete_locked(db, kind)
        if not isinstance(changes, dict) or not changes:
            raise ValueError("卡池修改不能为空")
        settings = dict(changes)
        if "entries" in settings:
            roster = pool_store.read_roster(db, kind)
            pool_store.replace_roster(db, kind, settings.pop("entries"), roster["revision"], eligible)
        if settings:
            # An empty roster can close both rare tabs. Validate the new effective
            # state inside the same transaction so filling and enabling is atomic.
            config = _gacha_config(db, kind, eligible)
            if "confirm_switch" in settings:
                if settings.pop("confirm_switch") is not True or settings != {"enabled": True} or not config["switch_token"]:
                    raise ValueError("请单独确认共用入口切换")
                settings["switch_token"] = config["switch_token"]
            elif "switch_token" in settings:
                raise ValueError("请在表单中确认切换")
            _update_config(db, settings, config["revision"], kind, eligible)
        return _pool_form(db, kind, eligible)
