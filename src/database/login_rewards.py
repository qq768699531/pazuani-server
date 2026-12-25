"""Store one versioned, complete login reward schedule per UTC month."""

import calendar
from datetime import date
import uuid

from .core import _sql, _write_transaction, connect


class RevisionConflict(Exception):
    pass


def month_length(month):
    if not isinstance(month, str) or len(month) != 7:
        raise ValueError("月份格式应为 YYYY-MM")
    try:
        first = date.fromisoformat(month + "-01")
    except ValueError:
        raise ValueError("无效的登录奖励月份") from None
    if first.isoformat()[:7] != month:
        raise ValueError("无效的登录奖励月份")
    return calendar.monthrange(first.year, first.month)[1]


def validate(month, rows):
    days = month_length(month)
    if not isinstance(rows, list) or (rows and len(rows) != days):
        raise ValueError(f"请配置完整的 {days} 天奖励或清空当月")
    for pos, row in enumerate(rows, 1):
        if (not isinstance(row, dict) or set(row) != {"kind", "amount"}
                or row["kind"] not in ("money", "anitama", "friend")
                or type(row["amount"]) is not int or not 1 <= row["amount"] < 2**31):
            raise ValueError(f"第 {pos} 次奖励类型或数量无效")


def schedule(conn, month):
    rows, revision = [], ""
    for day, kind, amount, version in conn.execute(_sql("login_rewards_month"), (month,)):
        if day != len(rows) + 1 or not version or (rows and version != revision):
            raise ValueError("登录奖励配置不完整")
        revision = version
        rows.append(dict(kind=kind, amount=amount))
    validate(month, rows)
    return dict(month=month, rows=rows, revision=revision)


def get(db, month):
    month_length(month)
    with connect(db) as conn:
        return schedule(conn, month)


def save(db, month, rows, expected):
    validate(month, rows)
    if not isinstance(expected, str):
        raise ValueError("请提供配置版本")
    with _write_transaction(db) as conn:
        if schedule(conn, month)["revision"] != expected:
            raise RevisionConflict
        if not rows:
            conn.execute(_sql("login_rewards_clear"), (month,))
        else:
            version = uuid.uuid4().hex
            conn.executemany(_sql("login_rewards_insert"), [
                (month, day, row["kind"], row["amount"], version)
                for day, row in enumerate(rows, 1)])
        return schedule(conn, month)
