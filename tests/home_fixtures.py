"""首页存档测试数据。"""

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json

from tests import player_fixtures
import database.commander
import database.core
import database.recovery
from game import commander_state, numeric_rules, recovery, server_clock
from game.home_state import MAX_INT, _project_in_transaction


def save_settings(db, user_id, display_name, settings):
    """Trusted internal settings writer, not a client-controlled state-granting API."""
    numeric_rules.validate_display_name(display_name)
    numeric_rules.validate_home_settings(settings)
    with database.commander.commander_transaction(db) as transaction:
        existing = transaction.home_settings(user_id)
        if existing is None:
            transaction.create_home_settings(user_id, display_name, dict(settings), [], [])
        else:
            transaction.update_home_settings(user_id, display_name, dict(settings), existing[2], existing[3])


def migrate_legacy(db, user_id, snapshot, commander_rules, resource_rules, *, now=None):
    """Import an operator-verified snapshot; never infer or overwrite player state."""
    required = {"experience", "money", "anitama", "stamina", "bp", "stamina_anchor",
                "bp_anchor", "display_name", "settings"}
    if not isinstance(snapshot, dict) or set(snapshot) != required:
        raise ValueError("complete legacy home snapshot required")
    numeric_rules.validate_display_name(snapshot["display_name"])
    numeric_rules.validate_home_settings(snapshot["settings"])
    if any(type(snapshot[key]) is not int or snapshot[key] < 0 for key in required - {
            "display_name", "settings"}):
        raise ValueError("invalid legacy home snapshot")
    now = server_clock.unix_seconds() if now is None else now
    if (type(now) is not int or not 0 <= now <= MAX_INT
            or any(snapshot[key] > MAX_INT for key in ("money", "anitama", "stamina_anchor", "bp_anchor"))
            or snapshot["stamina_anchor"] > now or snapshot["bp_anchor"] > now):
        raise ValueError("legacy home snapshot outside protocol or clock range")
    progress = commander_state._curve(commander_rules).gain(snapshot["experience"], 0)
    rules = commander_state.recovery_rules(progress.level, resource_rules)
    if snapshot["stamina"] > rules.stamina_max or snapshot["bp"] > rules.bp_max:
        raise ValueError("legacy resources exceed configured cap")
    digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    policy = (rules.stamina_max, rules.stamina_interval, rules.bp_max, rules.bp_interval)
    expected_recovery = (snapshot["stamina"], snapshot["stamina_anchor"],
                         snapshot["bp"], snapshot["bp_anchor"], *policy)
    with database.commander.commander_transaction(db) as transaction:
        if not transaction.save_exists(user_id):
            raise LookupError("save unavailable")
        previous = player_fixtures.home_migration(transaction, user_id)
        if previous is not None:
            if previous != digest:
                raise recovery.RecoveryConflict("legacy snapshot conflicts with prior migration")
            return
        experience = transaction.commander_experience(user_id)
        balance = transaction.wallet_balance(user_id)
        existing_recovery = transaction.read(user_id)
        settings = transaction.home_settings(user_id)
        expected_settings = dict(snapshot["settings"])
        if ((experience is not None and experience != snapshot["experience"])
                or (balance is not None and balance != (snapshot["money"], snapshot["anitama"]))
                or (existing_recovery is not None and existing_recovery != expected_recovery)
                or (settings is not None and (
                    settings[0] not in (None, snapshot["display_name"])
                    or settings[1] != snapshot["settings"]
                    or settings[2] != [] or settings[3] != []))):
            raise recovery.RecoveryConflict("legacy snapshot conflicts with existing player state")
        if experience is None:
            transaction.initialize_commander_experience(user_id, snapshot["experience"])
        if balance is None:
            transaction.create_wallet(user_id, snapshot["money"], snapshot["anitama"])
        if existing_recovery is None:
            transaction.save(user_id, *expected_recovery[:4], policy)
        if settings is None:
            transaction.create_home_settings(user_id, snapshot["display_name"], expected_settings, [], [])
        elif settings[0] is None:
            transaction.update_home_settings(user_id, snapshot["display_name"], expected_settings, [], [])
        player_fixtures.record_home_migration(transaction, user_id, digest)


def project(db, user_id, commander_rules, resource_rules, *, now=None):
    with database.commander.commander_transaction(db) as transaction:
        return _project_in_transaction(transaction, user_id, commander_rules, resource_rules, now)


@contextmanager
def recovery_transaction(path):
    with database.core._write_transaction(path) as connection:
        yield database.recovery.RecoveryTransaction(connection)


def update_recovery(db, user_id, rules, *, resource=None, amount=0, now=None):
    """教程完成后读取或消耗本地资源；不作为客户端直接授权的扣款接口。"""
    recovery.validate_request(rules, resource, amount)
    with recovery_transaction(db) as transaction:
        return recovery.update_in_transaction(transaction, user_id, rules, resource=resource, amount=amount, now=now)


@dataclass(frozen=True)
class CommanderProgress:
    level: int
    experience: int
    before_experience: int
    next_experience: int
    stamina_limit: int
    cost_limit: int
    friend_limit: int

    def __post_init__(self):
        if any(type(value) is not int or value < 0 for value in (
                self.level, self.experience, self.before_experience, self.next_experience,
                self.stamina_limit, self.cost_limit, self.friend_limit)):
            raise ValueError("invalid player progress")

    def home_fields(self):
        return {
            "user_status": {"lv": self.level, "exp": self.experience},
            "lv_status": {
                "pl_beforexp": self.before_experience,
                "pl_nextexp": self.next_experience,
                "pl_maxconsumption": self.stamina_limit,
                "pl_maxcost": self.cost_limit,
                "pl_maxfriend": self.friend_limit,
            },
        }
