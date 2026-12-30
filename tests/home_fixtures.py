"""首页存档测试数据。"""

from dataclasses import dataclass

from database import core
from database.commander import CommanderTransaction
from game import recovery
from game.home_state import _project_in_transaction
from game.domain.numeric_rules import validate_display_name, validate_home_settings


def save_settings(db, user_id, display_name, settings):
    """Trusted internal settings writer, not a client-controlled state-granting API."""
    validate_display_name(display_name)
    validate_home_settings(settings)
    with core.transaction(db, CommanderTransaction) as transaction:
        existing = transaction.home_settings(user_id)
        if existing is None:
            transaction.create_home_settings(user_id, display_name, dict(settings))
        else:
            transaction.update_home_settings(user_id, display_name, dict(settings))


def project(db, user_id, commander_rules, resource_rules, *, now=None):
    with core.transaction(db, CommanderTransaction) as transaction:
        return _project_in_transaction(transaction, user_id, commander_rules, resource_rules, now)


def update_recovery(db, user_id, rules, *, resource=None, amount=0, now=None):
    """教程完成后读取或消耗本地资源；不作为客户端直接授权的扣款接口。"""
    with core.transaction(db, CommanderTransaction) as transaction:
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
