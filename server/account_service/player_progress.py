"""Player progress and configurable, provisional local experience rules."""

from dataclasses import dataclass


MAX_INT = 2 ** 31 - 1


@dataclass(frozen=True)
class ExperiencePosition:
    level: int
    experience: int
    before_experience: int
    next_experience: int


@dataclass(frozen=True)
class ExperienceCurve:
    """Local cumulative-XP curve, not a reconstruction of original rules.

    Moving from level L to L+1 costs base + linear*(L-1) +
    quadratic*(L-1)**2. Coefficients must come from configuration.
    """

    base: int
    linear: int
    quadratic: int

    def __post_init__(self):
        if (type(self.base) is not int or not 1 <= self.base <= MAX_INT
                or any(type(value) is not int or not 0 <= value <= MAX_INT
                       for value in (self.linear, self.quadratic))):
            raise ValueError("invalid experience curve")

    def threshold(self, level):
        """Cumulative experience at the start of a one-based level."""
        if type(level) is not int or not 1 <= level <= MAX_INT + 1:
            raise ValueError("invalid level")
        n = level - 1
        return (self.base * n + self.linear * n * (n - 1) // 2
                + self.quadratic * n * (n - 1) * (2 * n - 1) // 6)

    def gain(self, experience, amount):
        """Return the position after a nonnegative gain; caller persists atomically."""
        if any(type(value) is not int or not 0 <= value <= MAX_INT
               for value in (experience, amount)):
            raise ValueError("invalid experience gain")
        total = experience + amount
        if total > MAX_INT:
            raise OverflowError("experience limit exceeded")
        if self.threshold(MAX_INT + 1) <= total:
            raise OverflowError("level limit exceeded")

        low, high = 1, min(total + 2, MAX_INT + 1)
        while low + 1 < high:
            middle = (low + high) // 2
            if self.threshold(middle) <= total:
                low = middle
            else:
                high = middle
        return ExperiencePosition(low, total, self.threshold(low), self.threshold(low + 1))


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
