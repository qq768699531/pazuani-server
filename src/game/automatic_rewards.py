"""Shared settlement inside the caller's login or campaign transaction."""
from dataclasses import dataclass

from database.core import StorageConflict
from database.mail import MailTransaction
from game import counters, shop_limits, wallet


# Android mypage_msg 686. A new delivery displaces the oldest message and its attachments.
MAIL_LIMIT = 300
CHARACTER_ATTACHMENT = "mail.character."


def deliver_mail(tx, user, uid, subject, body, received_at, is_html, money, anitama, *, item_id=None, item_num=0):
    mail = MailTransaction(tx)
    if not mail.save_exists(user):
        raise StorageConflict("player save not found")
    expired = mail.mail_ids_after(user, MAIL_LIMIT - 1)
    if expired:
        mail.delete_mail(user, expired, [CHARACTER_ATTACHMENT + key for key in expired])
    mail.insert_mail(user, uid, subject, body, received_at, is_html)
    mail.add_mail_reward(user, uid, money, anitama, item_id, item_num)


@dataclass(frozen=True)
class Credit:
    amount: int
    balance: int


def credit(tx, user, kind, amount, *, uid, title, timestamp):
    """Return only direct credits. Overflow mail is visible on opening, never twice."""
    if kind == "friend":
        before = tx.value(user, "friend")
        amount = min(amount, max(0, shop_limits.FRIEND_POINT_LIMIT - before))
        if not amount:
            return None
        return Credit(amount, counters.put(tx, user, "friend", before + amount))
    if kind not in ("money", "anitama"):
        raise ValueError("unknown automatic reward")
    delta = {kind: amount}
    try:
        balances = wallet.change(tx, user, **delta)
    except OverflowError:
        label = "両" if kind == "money" else "あに玉"
        deliver_mail(tx, user, uid, title, f"{label} × {amount}",
                     timestamp.strftime("%Y-%m-%dT%H:%M:%SZ"), 0,
                     delta.get("money", 0), delta.get("anitama", 0))
        return None
    return Credit(amount, balances[kind])
