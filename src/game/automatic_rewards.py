"""Shared settlement inside the caller's login or campaign transaction."""
from dataclasses import dataclass

from database import mail
from game import shop_limits
from game import wallet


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
        return Credit(amount, tx.put(user, "friend", before + amount))
    if kind not in ("money", "anitama"):
        raise ValueError("unknown automatic reward")
    delta = {kind: amount}
    try:
        balances = wallet.change(tx, user, **delta)
    except OverflowError:
        label = "両" if kind == "money" else "あに玉"
        inbox = mail.MailTransaction(tx.definition_connection())
        inbox.deliver_mail(user, uid, title, f"{label} × {amount}",
                           timestamp.strftime("%Y-%m-%dT%H:%M:%SZ"), 0,
                           delta.get("money", 0), delta.get("anitama", 0))
        return None
    return Credit(amount, balances[kind])
