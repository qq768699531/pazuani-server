"""Read and edit the pool form against one roster and settings revision."""

from database import core, gacha as pool_store, tables
from database.activities import Activities
from database.core import revision
from database.gacha import boss_offer, draw_cost, is_step, read_configs
from game import draw_settings, server_clock


def gacha_kinds(path, eligible, step_eligible):
    """Use the same effective switch as the editor, including scheduled pools."""
    with core.connect(path) as db, db:
        db.execute(core._sql("begin_pool_snapshot"))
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


def gacha_config(path, kind="friend", *, eligible=None):
    with core.connect(path) as db, db:
        db.execute(core._sql("begin_pool_snapshot"))
        return draw_settings.read(db, kind, eligible)


def update_gacha_config(path, changes, expected, kind="friend", *, eligible=None):
    with core._write_transaction(path) as db:
        return draw_settings.update(db, changes, expected, kind, eligible)


def _pool_form(db, kind, eligible):
    config = draw_settings.read(db, kind, eligible)
    roster = pool_store.read_roster(db, kind)
    sequence = db.fetch(tables.DrawPoolConfig, tables.DrawPoolConfig.sequence_no, kind=kind).fetchone()[0]
    token = revision((sequence, config["revision"], config["switch_token"], roster["revision"]))
    return dict(config["values"], kind=kind, sequence_no=sequence, form_revision=token,
                entries=roster["entries"], cost=config["cost"], empty=bool(config["empty"]),
                conflicts=config["conflicts"])


def pool_form(path, kind, eligible):
    with core.connect(path) as db, db:
        db.execute(core._sql("begin_pool_snapshot"))
        return _pool_form(db, kind, eligible)


def edit_pool(path, kind, expected, changes, eligible, *, delete=False):
    """Lock and version the config and shared roster together before any writes."""
    with core._write_transaction(path) as db:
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
            config = draw_settings.read(db, kind, eligible)
            if "confirm_switch" in settings:
                if settings.pop("confirm_switch") is not True or settings != {"enabled": True} or not config["switch_token"]:
                    raise ValueError("请单独确认共用入口切换")
                settings["switch_token"] = config["switch_token"]
            elif "switch_token" in settings:
                raise ValueError("请在表单中确认切换")
            draw_settings.update(db, settings, config["revision"], kind, eligible)
        return _pool_form(db, kind, eligible)
