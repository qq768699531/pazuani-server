"""Player progress snapshots; sources and level-up rules are not inferred."""

from dataclasses import dataclass


MAX_INT = 2 ** 31 - 1


@dataclass(frozen=True)
class PlayerProgress:
    level: int
    experience: int
    before_experience: int
    next_experience: int
    stamina_limit: int
    cost_limit: int
    friend_limit: int

    def __post_init__(self):
        if any(type(value) is not int or not 0 <= value <= MAX_INT for value in (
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
