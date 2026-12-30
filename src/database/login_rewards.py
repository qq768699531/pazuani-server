"""Store one versioned, complete login reward schedule per UTC month."""

import calendar
from datetime import date
import uuid

from . import tables
from .core import _write_transaction, connect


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
    for row in conn.find(tables.LoginRewards, order_by=(tables.LoginRewards.ordinal,), period=month):
        if row.ordinal != len(rows) + 1 or not row.revision or (rows and row.revision != revision):
            raise ValueError("登录奖励配置不完整")
        revision = row.revision
        rows.append(dict(kind=row.kind, amount=row.amount))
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
            conn.remove(tables.LoginRewards, period=month)
        else:
            version = uuid.uuid4().hex
            conn.sync(*(tables.LoginRewards(None, month, day, row["kind"], row["amount"], version)
                        for day, row in enumerate(rows, 1)))
        return schedule(conn, month)
