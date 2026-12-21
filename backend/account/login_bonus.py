"""UTC monthly login rewards. Project rules and v63000 evidence in docs/LOGIN_BONUS.md."""

from datetime import datetime, timezone

from database import activities, login_rewards, mail, gift_store
import server_clock
import shop_limits
import wallet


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
    common = 0
    if kind == "friend":
        before = tx.value(user, "friend")
        amount = min(amount, max(0, shop_limits.FRIEND_POINT_LIMIT - before))
        if not amount:
            return None
        common = tx.put(user, "friend", before + amount)
    else:
        delta = {kind: amount}
        try:
            wallet.change(tx, user, **delta)
        except OverflowError:
            # Both mail and login would add the currency on the client. Report it only at mail open.
            inbox = mail.MailTransaction(tx.definition_connection())
            inbox.deliver_mail(user, "login-" + today.date().isoformat(), "ログインボーナス",
                               f"{name} × {amount}", today.strftime("%Y-%m-%dT%H:%M:%SZ"), 0,
                               delta.get("money", 0), delta.get("anitama", 0))
            return None
    return dict(itemType=item_type, itemIconNo=icon, itemGetNum=amount,
                commonVar00=common, szItemName=name)


def request(db, user, mode):
    if type(mode) is not int or mode not in (0, 1):
        raise ValueError("invalid login reward mode")
    with activities.transaction(db) as tx:
        state = tx.tutorial_state(user)
        if state is None:
            return None
        now = server_clock.unix_seconds()
        today = datetime.fromtimestamp(now, timezone.utc)
        day, elapsed = divmod(now, 86400)
        if state[1] and mode == 0:
            gift_store.login(tx, user, now)
        month = today.strftime("%Y-%m")
        try:
            rows = login_rewards.schedule(tx.definition_connection(), month)["rows"] if state[1] else []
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
            tx.put(user, "login.last", now)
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
