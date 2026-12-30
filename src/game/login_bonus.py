"""UTC monthly login rewards."""
# 官方问答只确认每月一日重置。UTC、漏登保留累计及溢出转信均为项目规则。
# INetLoginBonusItemGetParam 的 rmode 区分预览和领取，预览不能占用当日资格。
# [资料来源](../../docs/SOURCES.md#赠礼与抽取)

from datetime import datetime, timezone

from database import core
from database.activities import Activities
from database import login_rewards, gift_store
from game import automatic_rewards
from game import server_clock


# MyPageLoginEventWinTask uses a private switch, not GlobalWork.UserItemType.
ITEMS = {
    "money": (4, 4, "両"),
    "friend": (5, 1000, "フレンドポイント"),
    "anitama": (6, 183, "あに玉"),
}


class Unavailable(Exception):
    pass


def _grant(tx, user, today, row):
    kind, amount = row["kind"], row["amount"]
    item_type, icon, name = ITEMS[kind]
    result = automatic_rewards.credit(tx, user, kind, amount, uid="login-" + today.date().isoformat(),
                                      title="ログインボーナス", timestamp=today)
    if result is None:
        return None
    return dict(itemType=item_type, itemIconNo=icon, itemGetNum=result.amount,
                commonVar00=result.balance if kind == "friend" else 0, szItemName=name)


def request(db, user, mode):
    if type(mode) is not int or mode not in (0, 1):
        raise ValueError("invalid login reward mode")
    with core.transaction(db, Activities) as tx:
        state = tx.tutorial_state(user)
        if state is None:
            return None
        now = server_clock.unix_seconds()
        today = datetime.fromtimestamp(now, timezone.utc)
        day, elapsed = divmod(now, 86400)
        if state[1] and mode == 0:
            # Count the MyPageLoginEventWinTask request as a visit even without a reward sheet.
            tx.put(user, "login.last", now)
            gift_store.login(tx, user, now)
        month = today.strftime("%Y-%m")
        try:
            rows = login_rewards.schedule(tx.connection.reader(shared=True), month)["rows"] if state[1] else []
        except ValueError as exc:
            raise Unavailable from exc
        total = tx.value(user, "login.total")
        response = dict(usedSheetNo=-1, iconList=[], iconNum=[], countLogin=0,
                        countLoginTotal=total, getItemLogin=None, getItemTotalLogin=None,
                        nextDaySec=86400-elapsed)
        if not rows:
            if mode == 1:
                raise Unavailable
            return response

        metric = "login.month." + month
        count = tx.value(user, metric)
        if not 0 <= count <= len(rows):
            raise Unavailable
        if mode == 0:
            if tx.value(user, "login.day", -1) >= day or count == len(rows):
                return response
            response["getItemLogin"] = _grant(tx, user, today, rows[count])
            tx.put(user, "login.day", day)
            count = tx.put(user, metric, count + 1)
            response["countLoginTotal"] = tx.put(user, "login.total", total + 1)

        # Six visible cells. The last page overlaps the preceding one in short months.
        page_index = max(count - 1, 0) // 6
        start = min(page_index * 6, len(rows) - 6)
        page = rows[start:start + 6]
        response.update(usedSheetNo=1 + page_index, countLogin=count - start,
                        iconList=[ITEMS[r["kind"]][1] for r in page],
                        iconNum=[r["amount"] for r in page])
        return response
