"""Raid availability and standings shared by home, friends and battle views."""
from dataclasses import dataclass

from game import counters


@dataclass(frozen=True)
class Discovery:
    starts: int
    ends: int
    enemies: tuple[int, ...]


# Historical footage is not a schedule for this server. See docs/BILIBILI.md.
DISCOVERY: Discovery | None = None


def discovery(now):
    if DISCOVERY and DISCOVERY.starts <= now < DISCOVERY.ends:
        return DISCOVERY
    return None


def standings(reader, user, now):
    period = discovery(now)
    metric = f"raid_points.{period.starts}" if period else reader.last_raid_metric()
    if metric is None:
        return 0, 0
    points = reader.value(user, metric)
    return points, counters.rank(reader, metric, points)
