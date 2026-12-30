from sqlalchemy import and_, case, delete, func, select, update

from . import tables
from .core import StorageConflict, require_save
from .activities import Activities
from .tables import ActivityProgress as Metric, MailRewards as Reward, PlayerMail as Mail

_MATCH = and_(Mail.user_id == Reward.user_id, Mail.uid == Reward.uid)


def mail_details(db, user, uid=None):
    columns = (Mail.subject, Mail.body, Mail.received_at, Mail.is_html, Mail.opened, Reward.money,
               Reward.anitama, Reward.claimed, Reward.item_id, Reward.item_num)
    if uid is None:
        columns = (Mail.uid, *columns)
    query = select(*columns).select_from(Mail).outerjoin(Reward, _MATCH).where(Mail.user_id == user)
    if uid is not None:
        return db.execute(query.where(Mail.uid == uid)).fetchone()
    return db.execute(query.order_by(Mail.received_at.desc(), Mail.uid.desc()).limit(100)).fetchall()


def update_unclaimed_reward(db, user, uid, money, anitama):
    db.change(Reward, dict(money=money, anitama=anitama), user_id=user, uid=uid, claimed=0)


def update_message(db, user, uid, values):
    db.change(Mail, dict(subject=values["subject"], body=values["body"], received_at=values["received_at"],
                         is_html=int(values["is_html"]), opened=int(values["opened"])), user_id=user, uid=uid)


class MailTransaction(Activities):
    def insert_mail(self, user_id, uid, subject, body, received_at, is_html, money, anitama, *,
                    item_id, item_num, limit):
        require_save(self.connection, user_id)
        expired = [row[3] for row in self.mail_page(user_id, 2**31 - 1, limit - 1)]
        if expired:
            for model in (Mail, Reward):
                self.connection.execute(delete(model).where(model.user_id == user_id, model.uid.in_(expired)))
            self.connection.execute(delete(Metric).where(
                Metric.user_id == user_id, Metric.metric.in_(["mail.character." + key for key in expired])))
        self.connection.add(tables.PlayerMail(user_id, uid, subject, body, received_at, is_html, 0))
        self.add_mail_reward(user_id, uid, money, anitama, item_id, item_num)

    def add_mail_reward(self, user_id, uid, money, anitama, item_id, item_num):
        if not self.connection.exists(tables.PlayerMail, user_id=user_id, uid=uid):
            raise StorageConflict("mail not found")
        self.connection.add(tables.MailRewards(user_id, uid, money, anitama, item_id, item_num, 0))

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
        return self.connection.execute(query).fetchall()

    def mark_rewards_claimed(self, user_id, rewards):
        keys = [row[0] for row in rewards]
        if keys:
            self.connection.execute(update(Reward).where(
                Reward.user_id == user_id, Reward.uid.in_(keys)).values(claimed=1))

    def mail_counts(self, user_id):
        return self.connection.execute(select(func.count(), func.count(case((Mail.opened == 0, 1))))
                                        .where(Mail.user_id == user_id)).fetchone()

    def mail_page(self, user_id, limit, offset):
        return self.connection.execute(select(Mail.opened, Mail.received_at, Mail.subject, Mail.uid)
                                        .where(Mail.user_id == user_id).order_by(Mail.received_at.desc(), Mail.uid.desc())
                                        .limit(limit).offset(offset)).fetchall()

    def mail_content(self, user_id, uid):
        return self.connection.fetch(
                   tables.PlayerMail, tables.PlayerMail.subject, tables.PlayerMail.body,
                   tables.PlayerMail.is_html, user_id=user_id, uid=uid).fetchone()

    def mark_mail_opened(self, user_id, uid):
        self.connection.change(tables.PlayerMail, dict(opened=1), user_id=user_id, uid=uid)

    def mark_all_mail_opened(self, user_id):
        self.connection.execute(update(Mail).where(
            Mail.user_id == user_id, Mail.opened == 0,
            ~select(Reward.uid).where(_MATCH, Reward.claimed != 1).exists()).values(opened=1))
