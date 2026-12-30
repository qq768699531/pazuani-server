"""服务端统一的 UTC 日历时间与 Unix 秒数。"""

import time
from datetime import datetime, timezone


def unix_seconds():
    return int(time.time())


def utc_now():
    return datetime.now(timezone.utc)


def format_utc(value, format_string):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("time must have a timezone")
    return value.astimezone(timezone.utc).strftime(format_string)


def utc_iso_timestamp():
    return utc_now().isoformat(timespec="seconds")


def week_end(now=None):
    now = unix_seconds() if now is None else now
    return (now // 604800 + 1) * 604800


def weekly_banner(end=None):
    """v63000 MyPageBattle displays inclusive dates alongside an exclusive expiry."""
    if end is None:
        end = week_end()

    def day(timestamp):
        return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y/%m/%d")

    return dict(cam_end_date=end, start_date=day(end - 604800), end_date=day(end - 1))
