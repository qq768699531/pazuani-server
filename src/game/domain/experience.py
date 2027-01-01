"""Cumulative experience for a configured level curve."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ExperiencePosition:
    level: int
    experience: int
    before_experience: int
    next_experience: int


@dataclass(frozen=True)
class ExperienceCurve:
    """Cumulative thresholds are the first XP values of each level."""

    base: int
    linear: int
    quadratic: int
    late_quadratic: int = 0
    taper: int = 0

    def __post_init__(self):
        if (type(self.base) is not int or self.base < 1
                or any(type(value) is not int or value < 0
                       for value in (self.linear, self.quadratic, self.late_quadratic, self.taper))
                or self.taper > self.late_quadratic):
            raise ValueError("invalid experience curve")

    def threshold(self, level):
        """Cumulative experience at the start of a one-based level."""
        if type(level) is not int or level < 1:
            raise ValueError("invalid level")
        n = level - 1
        # docs/VIDEO_923.md：5 级起增加 k*(L-4)*(L-2)，160 级后减去 taper*(L-160)²。
        m = max(0, n - 4)
        tail = max(0, n - 160)
        return (self.base * n + self.linear * n * (n - 1) // 2
                + self.quadratic * n * (n - 1) * (2 * n - 1) // 6
                + self.late_quadratic * m * (m + 1) * (2 * m + 7) // 6
                - self.taper * tail * (tail + 1) * (2 * tail + 1) // 6)

    def gain(self, experience, amount):
        """Return the position after a nonnegative gain; caller persists atomically."""
        if any(type(value) is not int or value < 0
               for value in (experience, amount)):
            raise ValueError("invalid experience gain")
        total = experience + amount
        level = self.level_for(total)
        return ExperiencePosition(level, total, self.threshold(level), self.threshold(level + 1))

    def level_for(self, total, *, cap=None):
        # 每级至少需要一点经验，武将还受自身等级上限约束。
        low, high = 1, total + 2
        if cap is not None:
            high = min(high, cap + 1)
        while low + 1 < high:
            middle = (low + high) // 2
            if self.threshold(middle) <= total:
                low = middle
            else:
                high = middle
        return low
