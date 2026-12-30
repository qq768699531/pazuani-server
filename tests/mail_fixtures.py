"""为测试投递指定时间和附件的邮件。"""

from game.automatic_rewards import deliver_mail
from sqlalchemy import select

from database import core
from database.mail import MailTransaction
from database.mail import Mail, Reward, _MATCH
from database.player import unopened_mail_count
from game.mail import MAX_INT


def delivered_mail(tx, user_id, uid):
    return tx.connection.execute(select(
        Mail.subject, Mail.body, Mail.received_at, Mail.is_html, Reward.money, Reward.anitama,
        Reward.item_id, Reward.item_num).select_from(Mail).outerjoin(Reward, _MATCH)
        .where(Mail.user_id == user_id, Mail.uid == uid)).fetchone()


def deliver(db, user_id, uid, subject, body, received_at, is_html, *, money=0, anitama=0):
    """本地投递；相同 uid 与内容可重试，内容冲突时不覆盖已有邮件。"""
    if (not isinstance(uid, str) or not uid
            or any(not isinstance(value, str) for value in (subject, body, received_at))
            or type(is_html) is not bool
            or any(type(value) is not int or not 0 <= value <= MAX_INT
                   for value in (money, anitama))):
        raise ValueError("invalid mail delivery")
    with core.transaction(db, MailTransaction) as transaction:
        if not transaction.save_exists(user_id):
            return None
        existing = delivered_mail(transaction, user_id, uid)
        if existing is not None:
            if existing != (subject, body, received_at, int(is_html), money, anitama, None, 0):
                raise ValueError("conflicting mail delivery")
            return True
        deliver_mail(transaction, user_id, uid, subject, body, received_at, int(is_html), money, anitama)
        return True


def count(db, user_id):
    unread = unopened_mail_count(db, user_id)
    return None if unread is None else {"notOpenNum": unread}
