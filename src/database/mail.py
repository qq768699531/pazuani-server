from contextlib import contextmanager

from sqlalchemy import and_, case, delete, func, select, update

from . import tables
from .core import StorageConflict, _require_save, connect
from .inventory import InventoryTransaction
from .player_queries import unread
from .tables import ActivityProgress as Metric, MailRewards as Reward, PlayerMail as Mail

# Android mypage_msg 686. A new delivery displaces the oldest message and its attachments.
MAIL_LIMIT = 300
_MATCH = and_(Mail.user_id == Reward.user_id, Mail.uid == Reward.uid)


def mail_details(user, uid=None):
    columns = (Mail.subject, Mail.body, Mail.received_at, Mail.is_html, Mail.opened, Reward.money,
               Reward.anitama, Reward.claimed, Reward.item_id, Reward.item_num)
    if uid is None:
        columns = (Mail.uid, *columns)
    query = select(*columns).select_from(Mail).outerjoin(Reward, _MATCH).where(Mail.user_id == user)
    if uid is not None:
        return query.where(Mail.uid == uid)
    return query.order_by(Mail.received_at.desc(), Mail.uid.desc()).limit(100)


class MailTransaction(InventoryTransaction):
    def delivered_mail(self, user_id, uid):
        return self._connection.execute(select(
            Mail.subject, Mail.body, Mail.received_at, Mail.is_html, Reward.money, Reward.anitama,
            Reward.item_id, Reward.item_num).select_from(Mail).outerjoin(Reward, _MATCH)
            .where(Mail.user_id == user_id, Mail.uid == uid)).fetchone()

    def deliver_mail(self, user_id, uid, subject, body, received_at, is_html, money, anitama, *,
                     item_id=None, item_num=0):
        _require_save(self._connection, user_id)
        expired = [row[3] for row in self.mail_page(user_id, 2**31 - 1, MAIL_LIMIT - 1)]
        if expired:
            for model in (Mail, Reward):
                self._connection.execute(delete(model).where(model.user_id == user_id, model.uid.in_(expired)))
            self._connection.execute(delete(Metric).where(
                Metric.user_id == user_id, Metric.metric.in_(["mail.character." + key for key in expired])))
        self._connection.add(tables.PlayerMail(user_id, uid, subject, body, received_at, is_html, 0))
        self.add_mail_reward(user_id, uid, money, anitama, item_id, item_num)

    def add_mail_reward(self, user_id, uid, money, anitama, item_id, item_num):
        if not self._connection.exists(tables.PlayerMail, user_id=user_id, uid=uid):
            raise StorageConflict("mail not found")
        self._connection.add(tables.MailRewards(user_id, uid, money, anitama, item_id, item_num, 0))

    def unclaimed_rewards(self, user_id, uid):
        query = (select(Reward.uid, Reward.money, Reward.anitama, Reward.item_id, Reward.item_num, Metric.value)
                 .select_from(Reward).join(Mail, _MATCH)
                 .outerjoin(Metric, and_(Metric.user_id == Reward.user_id,
                                         Metric.metric == func.concat("mail.character.", Reward.uid)))
                 .where(Reward.user_id == user_id, Reward.claimed == 0, Mail.opened == 0))
        if uid is not None:
            query = query.where(Reward.uid == uid)
        else:
            query = query.order_by(Mail.received_at, Mail.uid)
        return self._connection.execute(query).fetchall()

    def mark_rewards_claimed(self, user_id, rewards):
        keys = [row[0] for row in rewards]
        if keys:
            self._connection.execute(update(Reward).where(
                Reward.user_id == user_id, Reward.uid.in_(keys)).values(claimed=1))

    def unread_count(self, user_id):
        return self._connection.execute(unread(user_id)).fetchone()

    def mail_counts(self, user_id):
        return self._connection.execute(select(func.count(), func.count(case((Mail.opened == 0, 1))))
                                        .where(Mail.user_id == user_id)).fetchone()

    def mail_page(self, user_id, limit, offset):
        return self._connection.execute(select(Mail.opened, Mail.received_at, Mail.subject, Mail.uid)
                                        .where(Mail.user_id == user_id).order_by(Mail.received_at.desc(), Mail.uid.desc())
                                        .limit(limit).offset(offset)).fetchall()

    def mail_content(self, user_id, uid):
        return self._connection.fetch(
                   tables.PlayerMail, tables.PlayerMail.subject, tables.PlayerMail.body,
                   tables.PlayerMail.is_html, user_id=user_id, uid=uid).fetchone()

    def mark_mail_opened(self, user_id, uid):
        self._connection.change(tables.PlayerMail, dict(opened=1), user_id=user_id, uid=uid)

    def mark_all_mail_opened(self, user_id):
        self._connection.execute(update(Mail).where(
            Mail.user_id == user_id, Mail.opened == 0,
            ~select(Reward.uid).where(_MATCH, Reward.claimed != 1).exists()).values(opened=1))


@contextmanager
def mail_transaction(path, *, write=False):
    with connect(path) as connection:
        connection.begin(write=write)
        with connection:
            yield MailTransaction(connection)
